"""Extracción y fragmentación de HTML para el prototipo documental."""
import html
import re
import unicodedata
from html.parser import HTMLParser


def normalize(text):
    return re.sub(r'\s+', ' ', unicodedata.normalize('NFC', html.unescape(text))).strip()


class Extractor(HTMLParser):
    ignored = {'script', 'style', 'header', 'footer', 'table', 'nav', 'noscript'}
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.stack = []
        self.title = ''
        self.section = 'Introducción'
        self.heading = None
        self.heading_text = []
        self.parts = []
        self.buffer = []

    def flush(self):
        text = normalize(' '.join(self.buffer))
        if text:
            self.parts.append((self.section, text))
        self.buffer = []

    def handle_starttag(self, tag, attrs):
        tag = tag.lower()
        if self.stack or tag in self.ignored:
            if tag not in {'img', 'br', 'input', 'hr', 'meta', 'link'}:
                self.stack.append(tag)
            return
        if tag in {'h1', 'h2', 'h3'}:
            self.flush()
            self.heading = tag
            self.heading_text = []
        elif tag in {'p', 'div', 'li', 'br'}:
            self.flush()

    def handle_endtag(self, tag):
        tag = tag.lower()
        if self.stack:
            if tag in self.stack:
                self.stack = self.stack[:len(self.stack) - 1 - self.stack[::-1].index(tag)]
            return
        if tag == self.heading:
            value = normalize(' '.join(self.heading_text))
            if tag == 'h1' and not self.title:
                self.title = value
            elif value:
                self.section = value
            self.heading = None
        elif tag in {'p', 'div', 'li'}:
            self.flush()

    def handle_data(self, data):
        if not self.stack:
            (self.heading_text if self.heading else self.buffer).append(data)


def extract(raw, max_words=150):
    if max_words < 1:
        raise ValueError('max_words debe ser positivo')
    parser = Extractor()
    parser.feed(raw.decode('utf-8-sig', errors='strict'))
    parser.flush()
    sections = []
    for heading, text in parser.parts:
        words = text.split()
        for offset in range(0, len(words), max_words):
            sections.append({'section': heading, 'text': ' '.join(words[offset:offset + max_words])})
    if not parser.title or not sections:
        raise ValueError('HTML sin título h1 o contenido útil')
    return parser.title, sections


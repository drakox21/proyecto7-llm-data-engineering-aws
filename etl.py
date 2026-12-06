"""Extracción de texto de HTML, PDF con texto y Word DOCX."""
import html
import io
import pathlib
import re
import unicodedata
import zipfile
import xml.etree.ElementTree as ET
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


def extract_document(raw, filename, max_words=150):
    """Extrae contenido sin OCR; rechaza páginas PDF sin texto y DOC antiguos."""
    if not raw or len(raw) > 10 * 1024 * 1024:
        raise ValueError('El archivo debe tener entre 1 byte y 10 MiB')
    if max_words < 1:
        raise ValueError('max_words debe ser positivo')
    ext = pathlib.PurePath(filename).suffix.lower()
    if ext == '.html':
        return extract(raw, max_words)
    title = pathlib.PurePath(filename).stem
    parts = []
    if ext == '.pdf':
        from pypdf import PdfReader
        reader = PdfReader(io.BytesIO(raw))
        if reader.is_encrypted:
            raise ValueError('No se admiten PDF cifrados')
        if not reader.pages:
            raise ValueError('PDF sin páginas')
        for number, page in enumerate(reader.pages, 1):
            text = normalize(page.extract_text() or '')
            if not text:
                raise ValueError('Página %s sin texto extraíble; requiere OCR' % number)
            parts.append(('Página %s' % number, text))
    elif ext == '.docx':
        ns = {'w': 'http://schemas.openxmlformats.org/wordprocessingml/2006/main'}
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            info = archive.getinfo('word/document.xml')
            if info.file_size > 20 * 1024 * 1024:
                raise ValueError('DOCX descomprimido demasiado grande')
            root = ET.fromstring(archive.read(info))
        body = root.find('w:body', ns)
        if body is None:
            raise ValueError('DOCX sin cuerpo')
        heading = 'Contenido'
        for paragraph in body.findall('w:p', ns):
            text = normalize(' '.join(n.text or '' for n in paragraph.findall('.//w:t', ns)))
            if not text:
                continue
            style = paragraph.find('w:pPr/w:pStyle', ns)
            value = style.get('{%s}val' % ns['w'], '') if style is not None else ''
            if re.match(r'^(Heading|Title|T[ií]tulo|Encabezado)', value, re.I):
                heading = text
            else:
                parts.append((heading, text))
    else:
        raise ValueError('Formato no admitido: use HTML, PDF o DOCX')
    sections = []
    for heading, text in parts:
        words = text.split()
        for offset in range(0, len(words), max_words):
            sections.append({'section': heading, 'text': ' '.join(words[offset:offset + max_words])})
    if not sections:
        raise ValueError('Documento sin texto extraíble')
    return title, sections


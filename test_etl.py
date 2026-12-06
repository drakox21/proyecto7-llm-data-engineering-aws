import unittest
import io
import zipfile
from etl import extract, extract_document
from token_chunking import embed_chunks


class ExtractionTests(unittest.TestCase):
    def test_model_token_budget_splits_and_preserves_text(self):
        text = 'uno dos tres cuatro cinco seis'
        def fake_embed(section, body):
            return [1.0], len((section + ' ' + body).split())
        chunks = embed_chunks('seccion', text, fake_embed, max_tokens=3)
        self.assertEqual(' '.join(c['text'] for c in chunks), text)
        self.assertTrue(all(c['input_tokens'] <= 3 for c in chunks))

    def test_cleanup_sections_and_utf8(self):
        raw = '<html><header>cabecera</header><h1>Guía</h1><h2>Pasos</h2><p>uno &amp; dos</p><table><tr><td>secreto</td></tr></table><script>mal</script><footer>pie</footer></html>'.encode()
        title, chunks = extract(raw)
        self.assertEqual(title, 'Guía')
        self.assertEqual(chunks, [{'section': 'Pasos', 'text': 'uno & dos'}])

    def test_split_and_invalid_input(self):
        title, chunks = extract(b'<h1>T</h1><h2>A</h2><p>uno dos tres cuatro cinco</p>', max_words=2)
        self.assertEqual([x['text'] for x in chunks], ['uno dos', 'tres cuatro', 'cinco'])
        with self.assertRaises(ValueError):
            extract(b'<h1>T</h1><table><tr><td>x</td></tr></table>')

    def test_docx_headings_and_extract_tables(self):
        xml = '''<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>
        <w:p><w:pPr><w:pStyle w:val="Heading1"/></w:pPr><w:r><w:t>Recuperación</w:t></w:r></w:p>
        <w:p><w:r><w:t>Restaurar copia</w:t></w:r></w:p><w:tbl><w:tr><w:tc><w:p><w:r><w:t>omitido</w:t></w:r></w:p></w:tc></w:tr></w:tbl>
        </w:body></w:document>'''
        data = io.BytesIO()
        with zipfile.ZipFile(data, 'w') as z:
            z.writestr('word/document.xml', xml)
        title, chunks = extract_document(data.getvalue(), 'manual.docx')
        self.assertEqual(title, 'manual')
        self.assertEqual(chunks, [{'section': 'Recuperación', 'text': 'Restaurar copia'}, {'section':'Recuperación / Tabla', 'text':'omitido'}])

    def test_pdf_text_and_empty_page(self):
        from pypdf import PdfWriter
        from pypdf.generic import DecodedStreamObject, NameObject
        writer = PdfWriter()
        page = writer.add_blank_page(width=200, height=200)
        stream = DecodedStreamObject(); stream.set_data(b'BT /F1 12 Tf 20 100 Td (Prueba de respaldo) Tj ET')
        from pypdf.generic import DictionaryObject
        page[NameObject('/Resources')] = DictionaryObject({NameObject('/Font'): DictionaryObject({NameObject('/F1'): DictionaryObject({NameObject('/Type'): NameObject('/Font'), NameObject('/Subtype'): NameObject('/Type1'), NameObject('/BaseFont'): NameObject('/Helvetica')})})})
        page[NameObject('/Contents')] = writer._add_object(stream)
        data=io.BytesIO(); writer.write(data)
        _, chunks = extract_document(data.getvalue(), 'prueba.pdf')
        self.assertIn('Prueba de respaldo', chunks[0]['text'])
        blank=PdfWriter(); blank.add_blank_page(width=200,height=200); data=io.BytesIO(); blank.write(data)
        with self.assertRaisesRegex(ValueError, 'OCR'):
            extract_document(data.getvalue(), 'vacio.pdf')
        _, chunks = extract_document(data.getvalue(), 'vacio.pdf', pdf_ocr=lambda: {1:'texto reconocido'})
        self.assertEqual(chunks[0]['text'], 'texto reconocido')

    def test_docx_images_are_extracted(self):
        xml = '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body><w:p><w:r><w:t>Texto</w:t></w:r></w:p></w:body></w:document>'
        data = io.BytesIO()
        with zipfile.ZipFile(data, 'w') as z:
            z.writestr('word/document.xml', xml)
            z.writestr('word/media/image1.png', b'image-bytes')
        seen=[]
        _, chunks=extract_document(data.getvalue(), 'img.docx', image_handler=lambda name, raw: seen.append((name,raw)) or 'imagen guardada')
        self.assertEqual(seen, [('image1.png',b'image-bytes')])
        self.assertEqual(chunks[-1]['text'], 'imagen guardada')


if __name__ == '__main__':
    unittest.main()


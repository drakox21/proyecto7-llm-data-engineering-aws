import unittest
from etl import extract


class ExtractionTests(unittest.TestCase):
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


if __name__ == '__main__':
    unittest.main()


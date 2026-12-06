"""Crea un PDF escaneado y un DOCX con tabla e imagen para la demostración.

Solo para generar ejemplos: pip install pillow python-docx
"""
from PIL import Image, ImageDraw, ImageFont
from docx import Document
from docx.shared import Inches

image = Image.new('RGB', (1600, 600), 'white')
draw = ImageDraw.Draw(image)
font = ImageFont.load_default(size=60)
draw.text((70, 120), 'AWS BACKUP RECOVERY TEST', font=font, fill='black')
draw.text((70, 230), 'RESTORE THE DATABASE BACKUP', font=font, fill='black')
image.save('demo-ocr-imagen.png')
image.save('demo-escaneado.pdf', 'PDF', resolution=150)
doc = Document()
doc.add_heading('Manual de continuidad', 0)
doc.add_paragraph('Procedimiento de respaldo y recuperacion.')
table = doc.add_table(rows=2, cols=2)
for row, values in zip(table.rows, [('Servicio', 'Estado'), ('Base de datos', 'Recuperado')]):
    for cell, value in zip(row.cells, values):
        cell.text = value
doc.add_picture('demo-ocr-imagen.png', width=Inches(5))
doc.save('demo-tabla-imagen.docx')
print('Archivos sintéticos generados')


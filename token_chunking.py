"""División usando el conteo real devuelto por el modelo de embeddings."""

def embed_chunks(section, text, embed, max_tokens=150):
    """Devuelve texto, vector y número de tokens verificados para cada fragmento.

    embed(section, text) retorna (vector, tokens); puede generar varias llamadas.
    El límite incluye el encabezado que se envía al modelo.
    """
    if max_tokens < 1 or not text.strip():
        raise ValueError('Texto vacío o límite inválido')
    def split(value):
        vector, tokens = embed(section, value)
        if tokens <= max_tokens:
            return [{'section': section, 'text': value, 'vector': vector, 'input_tokens': tokens}]
        words = value.split()
        if len(words) > 1:
            middle = len(words) // 2
            left, right = ' '.join(words[:middle]), ' '.join(words[middle:])
        elif len(value) > 1:
            middle = len(value) // 2
            left, right = value[:middle], value[middle:]
        else:
            raise ValueError('El encabezado o una unidad mínima excede el límite de tokens')
        return split(left) + split(right)
    return split(text)


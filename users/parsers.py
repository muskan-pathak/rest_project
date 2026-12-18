import json
from rest_framework.parsers import JSONParser
from rest_framework.exceptions import ParseError

def reject_duplicate_keys(pairs):
    data = {}
    for key, value in pairs:
        if key in data:
            raise ValueError(
                f"Duplicate field '{key}' is not allowed."
            )


        data[key] = value


    return data


class CustomJSONParser(JSONParser):
    def parse(self, stream, media_type=None, parser_context=None):
        try:
            encoding = parser_context.get('encoding', 'utf-8')
            decoded_stream = stream.read().decode(encoding)


            return json.loads(
                decoded_stream,
                object_pairs_hook=reject_duplicate_keys
            )


        except (ValueError, UnicodeDecodeError) as exc:
            raise ParseError(str(exc))
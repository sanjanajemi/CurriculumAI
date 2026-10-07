"""Conservative deterministic whitespace cleaning; programming syntax is preserved without
LLM rewriting.

Belongs to knowledge; see docs/VIVA_GUIDE.md for the end-to-end design.
"""
import re

_CONTROL_TRANSLATION = {value: None for value in range(32) if value not in (9, 10, 13)}
_CONTROL_TRANSLATION.update({11: '\n', 12: '\n', 127: None, 0x85: '\n', 0x2028: '\n', 0x2029: '\n'})
_CODE_LINE = re.compile(
    r'^\s*(?:val|var|def|class|object|trait|import|package|given|enum|case|if|else|for|while|'
    r'return|try|catch|throw|new|public|private|protected|function|let|const)\b', re.MULTILINE)
_PROTECTED_SPANS = re.compile(r'(`[^`]*`|"(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])*\')')


def clean_text(text: str, *, preserve_spacing=False) -> str:
    """Normalize newline/control noise and prose whitespace while preserving code-like
    indentation, syntax and quoted text.
    """
    if not isinstance(text, str):
        raise TypeError('Cleaning requires text.')
    text = text.lstrip('\ufeff').replace('\r\n', '\n').replace('\r', '\n')
    text = text.translate(_CONTROL_TRANSLATION)
    if not text.strip():
        return ''
    # Prefer preserving ambiguous spacing over damaging Scala 3 indentation,
    # tables, quoted strings, code fences or multiline string literals.
    code_like = (preserve_spacing or '\t' in text or _CODE_LINE.search(text)
                 or re.search(r'^ {2,}\S|^\s*(?:```|~~~)', text, re.MULTILINE)
                 or any(marker in text for marker in ('{', '}', '=>', '<-', '==', '!=', '::', '"""', "'''")))
    if code_like:
        return text.strip('\n')
    lines = []
    for line in text.split('\n'):
        parts = _PROTECTED_SPANS.split(line)
        # Quoted/inline-code spans keep their exact interior whitespace.
        line = ''.join(part if index % 2 else re.sub(r'\s+', ' ', part)
                       for index, part in enumerate(parts)).strip(' ')
        lines.append(line)
    return re.sub(r'\n{3,}', '\n\n', '\n'.join(lines)).strip('\n')

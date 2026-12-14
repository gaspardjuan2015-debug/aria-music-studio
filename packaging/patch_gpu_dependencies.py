"""Fix audio-separator 0.47.0's provider-name comparison for ONNX's valid tuple options."""
import importlib.util
from pathlib import Path
base=Path(importlib.util.find_spec('audio_separator').origin).parent
path=base/'separator/architectures/mdx_separator.py'
old='            requested_provider = self.onnx_execution_provider[0] if self.onnx_execution_provider else None\n'
new=old+'            if isinstance(requested_provider, tuple):\n                requested_provider = requested_provider[0]\n'
text=path.read_text('utf-8')
if new not in text:
    assert old in text, 'Dependency changed; review patch before applying.'
    path.write_text(text.replace(old,new,1),'utf-8')
print('Provider diagnostics patch ready')

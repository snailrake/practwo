"""Browser bridge: execute the existing Python model, never a translated copy."""
import json
import platform
import sys

import numpy
import scipy
from pydantic import ValidationError

from .defaults import preset_payload
from .expressions import ModelError
from .model import SimulationConfig, prepare_scenario, random_exceedance, random_scenario, random_similar_profiles, simulate
from .verification import verify
from .preview import PreviewConfig, preview


def dispatch(operation: str, payload: str = '{}') -> str:
    try:
        if operation == 'presets':
            result = preset_payload()
        elif operation == 'environment':
            result = {'python': platform.python_version(), 'numpy': numpy.__version__,
                      'scipy': scipy.__version__, 'platform': sys.platform,
                      'engine': 'WebAssembly' if sys.platform == 'emscripten' else 'native'}
        elif operation == 'preview':
            result = preview(PreviewConfig(**json.loads(payload)))
        elif operation in {'random-scenario', 'random-system4', 'random-system4-cubic'}:
            result = random_scenario(operation.startswith('random-system4'), operation == 'random-system4-cubic')
        elif operation == 'random-exceedance':
            result = random_exceedance(SimulationConfig(**json.loads(payload)))
        elif operation == 'random-similar-profiles':
            result = random_similar_profiles(SimulationConfig(**json.loads(payload)))
        elif operation in {'simulate', 'verify'}:
            config = SimulationConfig(**json.loads(payload))
            result = simulate(config) if operation == 'simulate' else verify(config)
        elif operation == 'prepare-scenario':
            result = prepare_scenario(SimulationConfig(**json.loads(payload)))
        else:
            raise ModelError('Неизвестная операция расчёта')
        return json.dumps({'ok': True, 'result': result}, ensure_ascii=False, allow_nan=False)
    except ValidationError as exc:
        first = exc.errors(include_url=False)[0]
        field = '.'.join(map(str, first['loc']))
        return json.dumps({'ok': False, 'error': f"Проверьте параметр {field}: {first['msg']}"}, ensure_ascii=False)
    except (ModelError, ValueError, TypeError) as exc:
        return json.dumps({'ok': False, 'error': str(exc)}, ensure_ascii=False)

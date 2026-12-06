"""Crear o consultar una programación nativa de snapshots de OpenSearch."""
import argparse
import json
from advanced_validation import call

POLICY = 'bsg-copia-diaria'
PATH = '/_plugins/_sm/policies/' + POLICY
CONFIG = {
    'description': 'Copia diaria del índice del proyecto 7',
    'creation': {'schedule': {'cron': {'expression': '0 2 * * *', 'timezone': 'America/Lima'}}, 'time_limit': '1h'},
    'snapshot_config': {'indices': 'bsg-manuales-v1', 'repository': 'bsg-proyecto7',
                        'include_global_state': False, 'ignore_unavailable': False, 'partial': False},
    'enabled': True,
}

if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=['create', 'status'])
    args = parser.parse_args()
    # POST no modifica una política existente; evita reemplazar una configuración ajena.
    result = call('POST', PATH, CONFIG) if args.action == 'create' else call('GET', PATH)
    print(json.dumps(result, ensure_ascii=False))
    if args.action == 'status':
        print(json.dumps(call('GET', PATH + '/_explain'), ensure_ascii=False))


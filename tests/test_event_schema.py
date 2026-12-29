"""Dependency-free contract probes for the schema's small keyword subset.

This helper is not a general JSON Schema validator or a runtime importer.
Unknown keywords fail tests so schema changes require extending these probes.
"""
import json
import math
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
SCHEMA = json.loads((ROOT / 'schemas/events-0.1.0.schema.json').read_text(encoding='utf-8-sig'))


def validate(value, rule):
    if '$ref' in rule:
        return validate(value, SCHEMA['$defs'][rule['$ref'].split('/')[-1]])
    if 'oneOf' in rule:
        matches = 0
        for option in rule['oneOf']:
            try:
                validate(value, option)
                matches += 1
            except ValueError:
                pass
        if matches != 1:
            raise ValueError('oneOf')
    types = {'null': value is None, 'string': isinstance(value, str),
             'object': isinstance(value, dict), 'array': isinstance(value, list),
             'integer': type(value) is int,
             'number': type(value) in (int, float) and math.isfinite(value)}
    expected = rule.get('type', list(types))
    if isinstance(expected, str):
        expected = [expected]
    if not any(types[t] for t in expected):
        raise ValueError('type')
    if 'const' in rule and value != rule['const']:
        raise ValueError('const')
    if 'enum' in rule and value not in rule['enum']:
        raise ValueError('enum')
    if type(value) in (int, float):
        if not math.isfinite(value) or not rule.get('minimum', -math.inf) <= value <= rule.get('maximum', math.inf):
            raise ValueError('range')
    if isinstance(value, str) and len(value) < rule.get('minLength', 0):
        raise ValueError('length')
    if isinstance(value, dict):
        if not set(rule.get('required', [])) <= value.keys():
            raise ValueError('required')
        for key, child in rule.get('properties', {}).items():
            if key in value:
                validate(value[key], child)
    if isinstance(value, list):
        if rule.get('uniqueItems') and len(value) != len(set(value)):
            raise ValueError('unique')
        for item in value:
            validate(item, rule.get('items', {}))


class EventSchemaTests(unittest.TestCase):
    def fixture(self, name='valid'):
        return json.loads((ROOT / f'fixtures/events/{name}.json').read_text(encoding='utf-8-sig'))

    def test_examples(self):
        for name in ('valid', 'empty', 'failure'):
            with self.subTest(name=name):
                validate(self.fixture(name), SCHEMA)
        value = self.fixture()
        self.assertEqual(value['raw_ocr'][0]['text'], ' A?B ')
        self.assertEqual(value['normalized_text'][0]['text'], 'A?B')
        self.assertIsNone(value['events'][0]['event_type'])
        self.assertEqual(self.fixture('failure')['completion'], 'engine_error')

    def test_invalid_and_boundaries(self):
        for field, invalid in [('timestamp_ms', [-1, 2**63, 0.5, True]),
                               ('confidence', [-0.01, 1.01, 'unknown', math.nan]),
                               ('id', ['', None])]:
            for bad in invalid:
                with self.subTest(field=field, bad=bad):
                    value = self.fixture()
                    value['observations'][0][field] = bad
                    with self.assertRaises(ValueError):
                        validate(value, SCHEMA)
        for time in (0, 2**63 - 1):
            for confidence in (0, 1, None):
                value = self.fixture()
                value['observations'][0].update(timestamp_ms=time, confidence=confidence)
                validate(value, SCHEMA)

    def test_required_fields_and_version(self):
        for field in SCHEMA['required']:
            value = self.fixture()
            del value[field]
            with self.assertRaises(ValueError):
                validate(value, SCHEMA)
        for bad in ({}, None, [], {'schema_version': '9.0.0'}):
            with self.assertRaises(ValueError):
                validate(bad, SCHEMA)
        value = self.fixture()
        value['future_optional_field'] = True
        validate(value, SCHEMA)

    def test_fixture_provenance(self):
        value = self.fixture()
        seen = set()
        for layer in ('observations', 'raw_ocr', 'normalized_text', 'events', 'state'):
            records = value[layer]
            self.assertEqual([r['timestamp_ms'] for r in records],
                             sorted(r['timestamp_ms'] for r in records))
            layer_ids = set()
            for record in records:
                self.assertNotIn(record['id'], seen | layer_ids)
                self.assertLessEqual(set(record['provenance']['source_ids']), seen)
                layer_ids.add(record['id'])
                for unknown in record['unknowns']:
                    target = record
                    for part in unknown['path'].split('.'):
                        target = target[part]
                    self.assertIsNone(target)
            seen.update(layer_ids)

    def test_schema_keywords(self):
        allowed = {'$schema', '$id', '$defs', '$ref', 'title', 'type', 'required',
                   'properties', 'const', 'enum', 'oneOf', 'items', 'uniqueItems',
                   'minimum', 'maximum', 'minLength'}

        def walk(rule):
            self.assertFalse(set(rule) - allowed)
            for key in ('$defs', 'properties'):
                for child in rule.get(key, {}).values():
                    walk(child)
            for child in rule.get('oneOf', []):
                walk(child)
            if 'items' in rule:
                walk(rule['items'])
        walk(SCHEMA)

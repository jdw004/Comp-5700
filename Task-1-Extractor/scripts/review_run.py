"""Review a completed Task 1 run without changing its raw log or invoking Gemma.

Run from Task-1-Extractor:
python scripts/review_run.py docker-cis-v0.pdf docker-cis-v1.pdf \
  --run-dir outputs/windows-gpu-v0-v1 --output-dir submission/v0-v1
"""
import argparse
from collections import Counter, defaultdict
import hashlib
import json
from pathlib import Path
import shutil
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import yaml
from src.task1.consolidation import consolidate_kdes
from src.task1.outputs import _format_record, validate_yaml_schema
from src.task1.parsing import parse_model_response
from src.task1.pdf import validate_and_extract_pdfs
from src.task1.prompts import BUILDERS, RETRY_SUFFIX
from src.task1.quality import ASSESSMENT, NUMBER, VALIDATION_VERSION, RequirementValidator
from src.task1.schemas import ExtractionRecord, elements_to_dict


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def chunk_text(prompt):
    return prompt.split('BEGIN CURRENT DOCUMENT CHUNK\n', 1)[1].split('\nEND CURRENT DOCUMENT CHUNK', 1)[0]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('pdfs', nargs=2, type=Path)
    parser.add_argument('--run-dir', required=True, type=Path)
    parser.add_argument('--output-dir', required=True, type=Path)
    args = parser.parse_args()
    if args.output_dir.exists():
        parser.error('Use a fresh output directory; reviewed artifacts are never overwritten.')
    docs = validate_and_extract_pdfs(args.pdfs)
    raw_log = args.run_dir / 'llm_outputs.txt'
    checkpoint = args.run_dir / 'task1-checkpoint.jsonl'
    lines = checkpoint.read_text(encoding='utf-8').splitlines()
    manifest = json.loads(lines[0])
    assert manifest['task1_checkpoint'] == 1
    log = raw_log.read_bytes().decode('utf-8')
    records, offset = [], 0
    for line in lines[1:]:
        values = json.loads(line)
        values['pages'] = tuple(values['pages'])
        values['recoveries'] = tuple(values['recoveries'])
        record = ExtractionRecord(**values)
        block = _format_record(record)
        found = log.find(block, offset)
        assert found >= 0, 'Checkpoint invocation missing from the unchanged TEXT log'
        offset = found + len(block)
        doc = docs[record.input_position - 1]
        assert record.source_filename == doc.filename
        source = chunk_text(record.prompt)
        assert source in doc.text, 'Prompt source is absent from the supplied PDF'
        expected = BUILDERS[record.prompt_type](doc.filename, source)
        assert record.prompt == expected + (RETRY_SUFFIX if record.attempt == 2 else '')
        records.append(record)
    assert log.count('LLM Name\n') == len(records)

    report = {
        'model_id': 'google/gemma-3-1b-it',
        'inference_validation_version': 6,
        'review_validation_version': VALIDATION_VERSION,
        'checkpoint_fingerprint': manifest['fingerprint'],
        'model_calls': len(records),
        'retry_calls': sum(r.attempt > 1 for r in records),
        'status_counts': dict(Counter(r.status for r in records)),
        'raw_log_sha256': digest(raw_log),
        'checkpoint_sha256': digest(checkpoint),
        'first_invocation_utc': records[0].timestamp,
        'last_invocation_utc': records[-1].timestamp,
        'documents': [],
        'limitations': [
            'Assessed-title coverage is an automatic proxy, not semantic recall or a grading guarantee.',
            'All raw responses are retained; reviewed YAML is postprocessing of saved Gemma responses, not new inference.',
            'Names are merged only by normalized spelling; synonymous names may remain separate.',
            'Some legitimate directives are omitted by the model or conservative source validation.',
        ],
    }
    payloads = []
    for doc in docs:
        own = [r for r in records if r.input_position == doc.input_position]
        grouped = defaultdict(list)
        for r in own:
            grouped[(r.prompt_type, r.chunk_number)].append(r)
        expected_chunks = {r.total_chunks for r in own}
        assert len(expected_chunks) == 1
        total = expected_chunks.pop()
        selected = []
        for strategy in BUILDERS:
            for number in range(1, total + 1):
                group = grouped[(strategy, number)]
                valid = [r for r in group if r.status in ('valid', 'valid-recovered')]
                assert valid, f'Missing success: {doc.filename}, {strategy}, {number}'
                parents = [r for r in valid if not r.subchunk]
                if parents:
                    chosen = parents[-1:]
                else:
                    by_part = {r.subchunk: r for r in valid}
                    chosen = sorted(by_part.values(), key=lambda r: r.source_start)
                    parent_source = chunk_text(next(r.prompt for r in group if not r.subchunk))
                    start, end = chosen[0].source_start, chosen[0].source_start
                    for r in chosen:
                        assert r.source_start <= end < r.source_end, 'Gap in recovered source'
                        assert doc.text[r.source_start:r.source_end] == chunk_text(r.prompt)
                        end = r.source_end
                    assert doc.text[start:end] == parent_source, 'Incomplete recovered parent'
                for r in chosen:
                    assert r.finish_reason not in ('length', 'repetition')
                    selected.extend(parse_model_response(r.response).elements)
        accepted = consolidate_kdes(selected, source_text=doc.text)
        payload = elements_to_dict(accepted)
        validate_yaml_schema(payload)
        validator = RequirementValidator(doc.text)
        for element in accepted:
            for requirement in element.requirements:
                assert validator.assess(element.name, requirement).requirement == requirement
        titles = {NUMBER.match(s).group(1): s for s in validator.directives
                  if NUMBER.match(s) and ASSESSMENT.search(s)}
        represented = {NUMBER.match(s).group(1) for e in accepted for s in e.requirements
                       if NUMBER.match(s) and ASSESSMENT.search(s)}
        report['documents'].append({
            'filename': doc.filename, 'sha256': digest(doc.path),
            'pages': len(doc.pages), 'chunks_per_strategy': total,
            'completed_chunk_strategy_combinations': total * len(BUILDERS),
            'kdes': len(accepted),
            'requirement_associations': sum(len(e.requirements) for e in accepted),
            'distinct_requirements': len({s for e in accepted for s in e.requirements}),
            'assessed_titles_in_source': len(titles),
            'assessed_titles_in_yaml': len(titles.keys() & represented),
            'unrepresented_assessed_titles': [titles[k] for k in titles if k not in represented],
        })
        payloads.append((doc.path.stem + '-kdes.yaml', payload))

    # This is a completed-run review/export, not the inference publisher. Use a
    # fresh ordinary directory so exported files inherit its normal permissions.
    args.output_dir.mkdir(parents=True)
    for name, payload in payloads:
        path = args.output_dir / name
        with path.open('x', encoding='utf-8', newline='\n') as stream:
            yaml.safe_dump(payload, stream, sort_keys=False, allow_unicode=True, width=100)
        assert yaml.safe_load(path.read_text(encoding='utf-8')) == payload
        report['documents'][len(report.get('exported_yaml', []))]['yaml_sha256'] = digest(path)
        report.setdefault('exported_yaml', []).append(name)
    shutil.copyfile(raw_log, args.output_dir / 'llm_outputs.txt')
    assert digest(args.output_dir / 'llm_outputs.txt') == report['raw_log_sha256']
    (args.output_dir / 'review.json').write_text(json.dumps(report, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(report, indent=2))


if __name__ == '__main__':
    main()

'''
Posts this pull request's test coverage as a comment, or updates the one
posted before: the total, its change against the latest green maincheck run
on master, and every Python file the pull request touches.

Run by maincheck after `coverage json` has written coverage.json, with
GH_TOKEN, GITHUB_REPOSITORY and PR_NUMBER set.  It stands in for Coveralls'
comment and needs nothing outside this repository.
'''
from __future__ import annotations

import json
import os
import pathlib
import subprocess
import tempfile

MARKER = '<!-- maincheck-coverage -->'
REPO = os.environ['GITHUB_REPOSITORY']
PR = os.environ['PR_NUMBER']


def gh(*args: str) -> str:
    return subprocess.run(['gh', *args], check=True, capture_output=True, text=True).stdout


def baseline() -> dict | None:
    '''
    coverage.json from the latest maincheck run on master that passed, or
    None when there is none to compare with.
    '''
    try:
        runs = json.loads(gh('run', 'list', '-R', REPO, '--workflow', 'maincheck',
                             '--branch', 'master', '--event', 'push', '--status', 'success',
                             '-L', '1', '--json', 'databaseId'))
        if not runs:
            return None
        with tempfile.TemporaryDirectory() as where:
            gh('run', 'download', str(runs[0]['databaseId']), '-R', REPO,
               '-n', 'coverage', '-D', where)
            return json.loads((pathlib.Path(where) / 'coverage.json').read_text())
    except (subprocess.CalledProcessError, FileNotFoundError, json.JSONDecodeError):
        return None


def percent(summary: dict) -> float:
    return summary['percent_covered']


def change(now: float, before: float | None) -> str:
    if before is None:
        return ''
    delta = now - before
    if abs(delta) < 0.005:
        return ' (no change)'
    return f' ({delta:+.2f})'


def body(current: dict, base: dict | None) -> str:
    total = percent(current['totals'])
    baseTotal = percent(base['totals']) if base else None
    lines = [
        MARKER,
        '### Coverage',
        '',
        f'**{total:.2f}%**{change(total, baseTotal)} of '
        f"{current['totals']['num_statements']} statements, "
        f"{current['totals']['missing_lines']} not run.",
    ]
    if base is None:
        lines += ['', 'No passing maincheck run on master to compare with.']

    touched = [name for name in gh('pr', 'diff', PR, '-R', REPO, '--name-only').split()
               if name in current['files']]
    if touched:
        lines += ['', '| File touched | Coverage | Change | Not run |', '|---|---|---|---|']
        for name in sorted(touched):
            summary = current['files'][name]['summary']
            before = base['files'].get(name) if base else None
            was = percent(before['summary']) if before else None
            shift = change(percent(summary), was).strip(' ()') or ('new' if base else '')
            lines.append(f'| `{name}` | {percent(summary):.2f}% | {shift} '
                         f"| {summary['missing_lines']} |")
    return '\n'.join(lines) + '\n'


def post(text: str) -> None:
    '''
    Edits the comment posted before, if there is one, so a pull request
    keeps a single coverage comment.
    '''
    ids = gh('api', f'repos/{REPO}/issues/{PR}/comments', '--paginate', '-q',
             f'.[] | select(.user.login == "github-actions[bot]") '
             f'| select(.body | contains("{MARKER}")) | .id').split()
    if ids:
        gh('api', '-X', 'PATCH', f'repos/{REPO}/issues/comments/{ids[0]}', '-f', f'body={text}')
    else:
        gh('api', f'repos/{REPO}/issues/{PR}/comments', '-f', f'body={text}')


if __name__ == '__main__':
    post(body(json.loads(pathlib.Path('coverage.json').read_text()), baseline()))

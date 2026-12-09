"""Skip redundant scheduled updates only after a fresh, successful scheduled run."""
import json
import os
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CST = timezone(timedelta(hours=8))


def needs_update(event, feed, runs, now):
    if event != 'schedule':
        return True
    cutoff = now.astimezone(CST).replace(hour=9, minute=0, second=0, microsecond=0)
    last_success = feed.get('lastSuccessfulAt')
    if not last_success:
        return True
    observed = datetime.fromisoformat(last_success.replace('Z', '+00:00'))
    if observed < cutoff:
        return True
    # A successful push/manual preview is not proof that the scheduled email ran.
    # Full workflow success also confirms deployment (and email when enabled).
    return not any(
        run.get('event') == 'schedule'
        and run.get('head_branch') == 'master'
        and run.get('conclusion') == 'success'
        and datetime.fromisoformat(run['updated_at'].replace('Z', '+00:00')) >= observed
        for run in runs
    )


def main():
    event = os.environ.get('GITHUB_EVENT_NAME', 'workflow_dispatch')
    due = True
    if event == 'schedule':
        feed = json.loads((ROOT / 'data/feed.json').read_text(encoding='utf-8'))
        repo = os.environ['GITHUB_REPOSITORY']
        url = f'https://api.github.com/repos/{repo}/actions/workflows/daily.yml/runs?event=schedule&status=success&per_page=20'
        request = urllib.request.Request(url, headers={
            'Authorization': 'Bearer ' + os.environ['GITHUB_TOKEN'],
            'Accept': 'application/vnd.github+json',
            'User-Agent': 'AIInfraObservatory',
        })
        try:
            with urllib.request.urlopen(request, timeout=20) as response:
                runs = json.load(response)['workflow_runs']
            due = needs_update(event, feed, runs, datetime.now(CST))
        except (urllib.error.URLError, TimeoutError):
            print('Run history unavailable; proceeding with the update instead of skipping it.')
    value = str(due).lower()
    if os.environ.get('GITHUB_OUTPUT'):
        with open(os.environ['GITHUB_OUTPUT'], 'a', encoding='utf-8') as output:
            output.write(f'run_update={value}\n')
    print('Update required.' if due else 'Today already has a fresh, successful scheduled edition; skipping this catch-up check.')


if __name__ == '__main__':
    main()

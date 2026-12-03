"""Separate the on-site trial from the owner's working database and browser."""
from pathlib import Path
import os
import re


def trial_database(default):
    return Path(default).parent / "field-trial" / "workspace.sqlite3"


def validate_trial_path(trial, working):
    if trial.resolve() != trial.absolute() or working.resolve() == trial.resolve():
        raise ValueError("现场试用需要独立目录和工作库，请核对现场试用目录及默认工作库位置。")
    for path in [trial, *(Path(str(trial) + suffix) for suffix in ("-wal", "-shm", "-journal"))]:
        if path.is_symlink() or (path.exists() and (not path.is_file() or path.stat().st_nlink != 1)):
            raise ValueError("现场试用库或其附件指向了共享文件，请核对试用库位置。")


def trial_environment(db, variable):
    env = os.environ.copy()
    for name in ("QUESTION_MODEL_URL", "QUESTION_MODEL_NAME", "QUESTION_MODEL_KEY",
                 "QUESTION_LEARNER_ORIGIN", "QUESTION_STUDIO_ALLOWED_HOSTS", "RECORD_QUALITY_ALLOWED_HOSTS"):
        env.pop(name, None)
    env[variable] = str(db)
    return env


def render_trial_html(page, filename):
    """Mark only interactive HTML served from the known trial database."""
    page = page.replace(b"<html ", b"<html data-trial-workspace ", 1)
    page = page.replace(b"<title>", "<title>【现场试用】".encode(), 1)
    page = page.replace(b"</head>", b'<link rel="stylesheet" href="/static/trial-workspace.css"></head>', 1)
    if filename == "learner.html":
        link = ""
    elif filename == "pilot.html":
        link = '<a href="/">返回试用工作台</a>'
    else:
        link = '<a href="/static/pilot.html">试用验收</a>'
    notice = ('<div class="trial-workspace-notice"><strong>现场试用库</strong>'
              '<span>操作单独保存在本机，重开可继续。</span>' + link + '</div>').encode()
    return re.sub(rb"(<body\b[^>]*>)", lambda match: match[0] + notice, page, count=1)

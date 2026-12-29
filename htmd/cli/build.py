from pathlib import Path
import subprocess
import sys
import warnings

import click
from flask import Flask

from .. import site
from ..utils import (
    send_stderr,
    sync_posts,
)
from .verify import verify


warnings.filterwarnings('ignore', '.*Nothing frozen for endpoints.*')


@click.command('build', short_help='Create static version of the site.')
@click.pass_context
@click.option(
    '--minify-css', '--css-minify',
    '/--no-minify-css', '--no-css-minify',
    default=None,
    help='If CSS should be minified',
    is_flag=True,
    show_default=True,
)
@click.option(
    '--minify-js', '--js-minify',
    '/--no-minify-js', '--no-js-minify',
    default=None,
    help='If JavaScript should be minified',
    is_flag=True,
    show_default=True,
)
def build(
    ctx: click.Context,
    *,
    minify_css: bool,
    minify_js: bool,
) -> None:
    app = site.create_app(minify_css=minify_css, minify_js=minify_js)
    ctx.ensure_object(dict)
    ctx.obj['flask_app'] = app
    ctx.invoke(verify)
    # If verify fails sys.exit(1) will run

    sync_posts(app)

    freezer = site.freezer
    try:
        freezer.freeze()
    except ValueError as exc:
        send_stderr(str(exc))
        sys.exit(1)

    build_dir = app.config['FREEZER_DESTINATION']
    try:
        click.secho('Running Pagefind indexing...', fg='cyan')
        index_site(app, build_dir / app.config['PAGEFIND_OUTPUT'])
    except subprocess.CalledProcessError as e:  # pragma: no cover
        click.secho(f'Pagefind failed: {e.stderr}', fg='red', err=True)

    msg = f'Static site was created in {build_dir}'
    click.secho(msg, fg='green')


def index_site(app: Flask, output: Path) -> None:
    build_dir = app.config['FREEZER_DESTINATION']
    exclude = app.config['PAGEFIND_EXCLUDE_SELECTORS']
    keep_index_url = app.config['PAGEFIND_KEEP_INDEX_URL']
    cmd = [
        sys.executable, '-m', 'pagefind',
        '--site', str(build_dir),
        '--output-path', str(output),
        '--exclude-selectors', ','.join(exclude),
    ]

    if keep_index_url:
        cmd.append('--keep-index-url')
    subprocess.run(cmd, check=True, capture_output=True, text=True)  # noqa: S603

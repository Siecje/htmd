from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import threading
import time
import uuid

from click.testing import CliRunner
from flask import Flask
import htmd.cli.preview as preview_module
from htmd.utils import atomic_write
import niquests
import pytest
from watchdog.events import (
    DirCreatedEvent,
    DirDeletedEvent,
    DirMovedEvent,
    FileCreatedEvent,
    FileDeletedEvent,
    FileModifiedEvent,
)
from werkzeug.serving import BaseWSGIServer  # noqa: TC002

from utils import (
    http_get,
    set_config_field,
    set_example_contents,
    set_example_to_draft,
    set_example_to_draft_build,
)
from utils_preview import run_preview


@pytest.fixture
def unused_port() -> int:
    with socket.socket(socket.AF_INET6, socket.SOCK_STREAM) as s:
        s.bind(('::1', 0))
        name = s.getsockname()
        port: int = name[1]
        return port


@contextmanager
def run_preview_subprocess(
    args: list[str] | None = None,
    *,
    max_tries: int = 10_000,
) -> Generator[str]:
    cmd = [sys.executable, '-m', 'htmd', 'preview']
    if args:
        cmd += args
    else:
        args = []

    task = subprocess.Popen(  # noqa: S603
        cmd,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )

    host = '::1'
    port = '9090'
    for i, arg in enumerate(args):
        if arg in {'--host', '-h'} and i + 1 < len(args):
            host = args[i + 1]
        if arg in {'--port', '-p'} and i + 1 < len(args):
            port = args[i + 1]
    url_host = f'[{host}]' if ':' in host and not host.startswith('[') else host
    base_url = f'http://{url_host}:{port}'
    try:
        for _ in range(max_tries):  # pragma: no branch
            try:
                with socket.create_connection((host, port), timeout=0.05):
                    break
            except (ConnectionRefusedError, OSError):
                time.sleep(0.05)
        yield base_url
    finally:
        task.terminate()
        try:
            task.wait(timeout=2.0)
        except subprocess.TimeoutExpired:  # pragma: no cover
            task.kill()
            task.wait()


def test_preview_lifecycle(run_start: CliRunner) -> None:
    saved_url = ''
    with run_preview(run_start) as live_url:
        response = http_get(live_url)
        assert response.status_code == 200  # noqa: PLR2004
        saved_url = live_url

    # After the 'with' block, the server should be shut down
    with pytest.raises(niquests.exceptions.ConnectionError):
        http_get(saved_url)


def test_preview_search(run_start: CliRunner) -> None:
    published = Path('build/pagefind/pagefind-entry.json')
    published.parent.mkdir(parents=True)
    published.write_text('existing build')

    with run_preview(run_start) as base_url:
        for name in ('pagefind-ui.js', 'pagefind-ui.css', 'pagefind.js'):
            response = http_get(f'{base_url}/pagefind/{name}', timeout=15)
            assert response.status_code == 200  # noqa: PLR2004

        entry = http_get(f'{base_url}/pagefind/pagefind-entry.json')
        assert entry.json()['languages']['en']['page_count'] > 0
        missing = http_get(f'{base_url}/pagefind/missing.js')
        assert missing.status_code == 404  # noqa: PLR2004

    assert published.read_text() == 'existing build'


def test_preview_reindexes_pages(run_start: CliRunner) -> None:
    set_config_field('pagefind', 'output', 'custom')
    servers: list[BaseWSGIServer] = []
    with run_preview(run_start, webserver_collector=servers) as base_url:
        url = f'{base_url}/custom/pagefind-entry.json'
        before = http_get(url, timeout=15).json()['languages']['en']
        app = servers[0].app
        assert isinstance(app, Flask)
        refresh = app.config['refresh_event']
        refresh.clear()

        atomic_write(Path('pages/about.html'), '<html><body>New content</body></html>')
        assert refresh.wait(timeout=5)
        refresh.clear()
        after = http_get(url, timeout=15).json()['languages']['en']
        assert after['hash'] != before['hash']


def test_preview_css_minify_js_minify(run_start: CliRunner) -> None:
    args = ['--css-minify', '--js-minify']
    urls = (
        (200, '/static/style.min.css'),
        (404, '/static/style.css'),
        (200, '/static/scripts.min.js'),
        (404, '/static/scripts.js'),
    )
    # Create the only JavaScript file
    js_path = Path('static') / 'scripts.js'
    atomic_write(js_path, 'document.getElementsByTagName("body");')

    minify_css_path = Path('build') / 'static' / 'style.min.css'
    assert not minify_css_path.exists()
    minify_js_path = Path('build') / 'static' / 'scripts.min.js'
    assert not minify_js_path.exists()

    # When preview starts scripts.min.js and style.min.css will be created
    with (
        run_preview(run_start, args) as base_url,
        niquests.Session() as session,
    ):
        assert minify_js_path.exists()
        assert minify_css_path.exists()
        for status, url in urls:
            response = http_get(base_url + url, session=session)
            assert response.status_code == status, url


def test_preview_no_css_minify_js_minify(run_start: CliRunner) -> None:
    args = ['--no-css-minify', '--js-minify']
    urls = (
        (200, '/static/style.css'),
        (404, '/static/style.min.css'),
        (200, '/static/scripts.min.js'),
        (404, '/static/scripts.js'),
    )
    js_path = Path('static') / 'scripts.js'
    js_path.write_text('document.getElementsByTagName("body");')

    css_path = Path('static') / 'style.css'
    assert css_path.exists()

    minified_js_path = Path('build') / 'static' / 'scripts.min.js'
    minified_css_path = Path('build') / 'static' / 'style.min.css'
    assert not minified_js_path.exists()
    assert not minified_css_path.exists()

    with (
        run_preview(run_start, args) as base_url,
        niquests.Session() as session,
    ):
        assert minified_js_path.exists()
        assert not minified_css_path.exists()
        for status, url in urls:
            response = http_get(base_url + url, session=session)
            assert response.status_code == status, url


def test_preview_css_minify_no_js_minify(run_start: CliRunner) -> None:
    args = ['--css-minify', '--no-js-minify']
    urls = (
        (404, '/static/style.css'),
        (200, '/static/style.min.css'),
        (404, '/static/scripts.min.js'),
        (200, '/static/scripts.js'),
    )
    js_path = Path('static') / 'scripts.js'
    js_path.write_text('document.getElementsByTagName("body");')
    with (
        run_preview(run_start, args) as base_url,
        niquests.Session() as session,
    ):
        for status, url in urls:
            response = http_get(base_url + url, session=session)
            assert response.status_code == status, url


def test_preview_no_css_minify_no_js_minify(run_start: CliRunner) -> None:
    args = ['--no-css-minify', '--no-js-minify']
    urls = (
        (200, '/static/style.css'),
        (200, '/static/new.js'),
        (404, '/static/style.min.css'),
        (404, '/static/new.min.js'),
    )
    js_path = Path('static') / 'new.js'
    js_path.write_text('document.getElementsByTagName("body");')
    with (
        run_preview(run_start, args) as base_url,
        niquests.Session() as session,
    ):
        for status, url in urls:
            response = http_get(base_url + url, session=session)
            assert response.status_code == status, url


@pytest.mark.parametrize('static_dir', [
    'static',
    'foo',
])
def test_preview_css_changes(run_start: CliRunner, static_dir: str) -> None:
    if static_dir != 'static':
        set_config_field('folders', 'static', static_dir)
        # Ensure directory exists
        Path(static_dir).mkdir(exist_ok=True)

    set_config_field('static', 'minify_css', True)  # noqa: FBT003
    url = '/static/style.min.css'
    new_style = 'p {color: red;}'
    expected = new_style.replace(' ', '').replace(';', '')
    css_path = Path(static_dir) / 'style.css'
    if css_path.exists():
        existing_content = css_path.read_text()
    else:
        assert static_dir != 'static'
        existing_content = ''
    new_content = existing_content + '\n' + expected + '\n'
    with (
        run_preview(run_start) as base_url,
        niquests.Session() as session,
    ):
        response = http_get(base_url + url, session=session)
        before = response.text
        assert before is not None
        assert expected not in before

        atomic_write(css_path, new_content)

        # Ensure new style is served
        read_timeout = False
        after = before
        max_attempts = 50
        attempts = 1

        while before == after and attempts < max_attempts:
            try:
                response = http_get(base_url + url, session=session)
            except (
                niquests.exceptions.ChunkedEncodingError,
                niquests.exceptions.ConnectionError,
                niquests.exceptions.ReadTimeout,
            ):  # pragma: no cover
                # Check if server actually died
                try:
                    http_get(base_url, session=session)
                except (
                    niquests.exceptions.ChunkedEncodingError,
                    niquests.exceptions.ConnectionError,
                    niquests.exceptions.ReadTimeout,
                ):  # pragma: no cover
                    read_timeout = True
                    break
            else:
                assert response.text is not None
                after = response.text
            attempts += 1

    assert (
        not read_timeout
    ), 'Preview server crashed or reloaded unexpectedly.'
    assert before != after
    assert after is not None
    assert expected in after


@pytest.mark.parametrize('static_dir', [
    'static',
    'foo',
])
def test_preview_js_changes(run_start: CliRunner, static_dir: str) -> None:
    js_path = Path(static_dir) / 'script.js'
    if static_dir != 'static':
        set_config_field('folders', 'static', static_dir)

        # Ensure directory exists
        Path(static_dir).mkdir(exist_ok=True)

        # Create file to test modified files update
        js_path.write_text('document.getElementByTagName("div")')

    set_config_field('static', 'minify_js', True)  # noqa: FBT003
    url = '/static/script.min.js'
    expected = 'document.getElementByTagName("body")'

    with (
        run_preview(run_start) as base_url,
        niquests.Session() as session,
    ):
        response = http_get(base_url + url, session=session)
        before = response.text
        assert before is not None
        assert expected not in before

        if static_dir != 'static':
            assert js_path.exists()

        atomic_write(js_path, expected)

        # Ensure new script is served
        read_timeout = False
        after = before
        max_attempts = 50
        attempts = 1

        # JS changes can be seen without stopping webserver
        while before == after and attempts < max_attempts:
            try:
                response = http_get(base_url + url, session=session)
            except (
                niquests.exceptions.ChunkedEncodingError,
                niquests.exceptions.ConnectionError,
                niquests.exceptions.ReadTimeout,
            ):  # pragma: no cover
                read_timeout = True  # pragma: no cover
                break
            else:
                assert response.text is not None
                after = response.text

            attempts += 1

    assert read_timeout is False, 'Preview did reload.'
    assert before != after
    assert after is not None
    assert expected in after


def test_preview_js_modified_but_no_changes(run_start: CliRunner) -> None:
    js_path = Path('static') / 'script.js'

    # Create file to test modified files update
    js_path.write_text('document.getElementByTagName("div")')

    url = '/static/script.min.js'
    with (
        run_preview(run_start) as base_url,
        niquests.Session() as session,
    ):
        response = http_get(base_url + url, session=session)
        before = response.text

        # Modify file without changes
        atomic_write(js_path, 'document.getElementByTagName("div")')

        # Ensure webserver did not reload
        read_timeout = False
        after = before
        max_attempts = 20
        attempts = 1

        while after == before and attempts < max_attempts:
            try:
                response = http_get(base_url + url, session=session)
            except (
                niquests.exceptions.ChunkedEncodingError,
                niquests.exceptions.ConnectionError,
                niquests.exceptions.ReadTimeout,
            ):  # pragma: no cover
                # happens during restart
                read_timeout = True
                break
            else:
                after = response.text

            attempts += 1

    assert read_timeout is False, 'Preview did reload.'
    assert before == after


@pytest.mark.parametrize('posts_dir', [
    'posts',
    'bar',
])
def test_preview_when_posts_change(
    run_start: CliRunner,
    posts_dir: str,
) -> None:
    if posts_dir != 'posts':
        # Change static directory in config.toml
        set_config_field('folders', 'posts', posts_dir)

        # Ensure directory exists
        Path(posts_dir).mkdir(exist_ok=True)

    title = 'Test Title'
    expected = 'This is the content.'
    post_file_contents = (
        '---\n' +
        f'title: {title}\n' +
        'published: 2025-11-05\n' +
        '...\n' +
        f'{expected}\n'
    )
    post_path = Path(posts_dir) / 'example.md'
    with (
        run_preview(run_start) as base_url,
        niquests.Session() as session,
    ):
        response = http_get(base_url, session=session)
        before = response.text
        assert before is not None
        assert expected not in before
        assert title not in before

        # file will be new when posts_dir != 'posts'
        atomic_write(post_path, post_file_contents)

        # Ensure new sentence is available without reload
        read_timeout = False
        after = before
        max_attempts = 50
        attempts = 1
        while after == before and attempts < max_attempts:
            try:
                response = http_get(base_url, session=session)
            except (
                niquests.exceptions.ChunkedEncodingError,
                niquests.exceptions.ConnectionError,
                niquests.exceptions.ReadTimeout,
            ):  # pragma: no cover
                # happens during restart
                read_timeout = True
                break
            else:
                assert response.text is not None
                after = response.text

            attempts += 1

        assert read_timeout is False, 'Preview did reload.'
        assert before != after
        assert after is not None
        assert expected in after
        assert title in after


def test_preview_subprocess_default_port(
    run_start: CliRunner,  # noqa: ARG001
) -> None:
    with run_preview_subprocess() as base_url:
        response = http_get(base_url)
        assert response.status_code == 200  # noqa: PLR2004


def test_preview_subprocess_host(
    run_start: CliRunner,  # noqa: ARG001
) -> None:
    with run_preview_subprocess(['--host', 'localhost']) as base_url:
        response = http_get(base_url)
        assert response.status_code == 200  # noqa: PLR2004


@pytest.mark.parametrize('pages_dir', [
    'pages',
    'bar',
])
def test_preview_shows_pages_change_without_reload(
    run_start: CliRunner,  # noqa: ARG001
    unused_port: int,
    pages_dir: str,
) -> None:
    if pages_dir != 'pages':
        # Change static directory in config.toml
        set_config_field('folders', 'pages', pages_dir)

        # Ensure directory exists
        Path(pages_dir).mkdir(exist_ok=True)
        # Move example page into new pages folder
        shutil.copy(Path('pages') / 'about.html', Path(pages_dir))

    url = '/about/'
    unique_id = str(uuid.uuid4())
    expected = f'This is new {unique_id}.'
    page_path = Path(pages_dir) / 'about.html'
    contents = page_path.read_text()

    contents = contents.replace(
        '</p>',
        f' {expected}</p>',
    )
    with (
        run_preview_subprocess(['--port', str(unused_port)]) as base_url,
        niquests.Session() as session,
    ):
        response = http_get(base_url + url, session=session)
        before = response.text
        assert before is not None
        assert expected not in before

        atomic_write(page_path, contents)

        # Ensure new sentence is available after change
        read_timeout = False
        after = before
        max_attempts = 50
        attempts = 1

        # Since HTML changes can be seen without reloading
        while before == after and attempts < max_attempts:
            try:
                response = http_get(base_url + url, session=session)
            except (
                niquests.exceptions.ChunkedEncodingError,
                niquests.exceptions.ConnectionError,
                niquests.exceptions.ReadTimeout,
            ):  # pragma: no cover
                # happens during restart
                read_timeout = True  # pragma: no cover
                break
            else:
                assert response.text is not None
                after = response.text

            attempts += 1

        assert read_timeout is False, 'Preview did reload.'
        assert before != after, 'Page did not change.'
        assert after is not None
        assert expected in after


def test_preview_shows_new_pages(run_start: CliRunner) -> None:
    page_path = Path('pages') / 'about.html'
    contents = page_path.read_text()

    new_path_path = Path('pages') / 'new.html'
    expected = 'This is new.'
    contents = contents.replace(
        '</p>',
        f' {expected}</p>',
    )
    url = '/new/'
    with (
        run_preview(run_start) as base_url,
        niquests.Session() as session,
    ):
        response = http_get(base_url + url, session=session)
        before = response.text
        assert response.status_code == 404  # noqa: PLR2004
        assert before is not None
        assert expected not in before

        atomic_write(new_path_path, contents)

        # Ensure new sentence is available after change
        read_timeout = False
        after = before
        max_attempts = 50
        attempts = 1

        # Since HTML changes can be seen without reloading
        while before == after and attempts < max_attempts:
            try:
                response = http_get(base_url + url, session=session)
            except (
                niquests.exceptions.ChunkedEncodingError,
                niquests.exceptions.ConnectionError,
                niquests.exceptions.ReadTimeout,
            ):  # pragma: no cover
                # happens during restart
                read_timeout = True  # pragma: no cover
                break
            else:
                assert response.text is not None
                after = response.text

            attempts += 1

        assert read_timeout is False, 'Preview did reload.'
        assert before != after
        assert after is not None
        assert expected in after


def test_preview_drafts(run_start: CliRunner) -> None:
    set_example_to_draft()
    success = 200

    urls = (
        (404, '/2014/'),
        (404, '/2014/10/'),
        (404, '/2014/10/30/'),
        (404, '/2014/10/30/example/'),
        (404, '/tags/first/'),
        (404, '/author/Taylor/'),
    )
    not_in = (
        '/',
        '/blog/',
    )
    # drafts should not appear
    with (
        run_preview(run_start) as base_url,
        niquests.Session() as session,
    ):
        for status, url in urls:
            response = http_get(base_url + url, session=session)
            assert response.status_code == status, url

        for url in not_in:
            response = http_get(base_url + url, session=session)
            assert response.status_code == success, url
            assert response.text is not None
            assert 'Example Post' not in response.text

    # drafts should appear
    args = ['--drafts']
    with (
        run_preview(run_start, args) as base_url,
        niquests.Session() as session,
    ):
        for _status, url in urls:
            response = http_get(base_url + url, session=session)
            assert response.status_code == success, url

        for url in not_in:
            response = http_get(base_url + url, session=session)
            assert response.status_code == success, url
            assert response.text is not None
            assert 'Example Post' in response.text

    set_example_to_draft_build()
    urls = (
        (404, '/2014/'),
        (404, '/2014/10/'),
        (404, '/2014/10/30/'),
        (200, '/2014/10/30/example/'),
        (200, '/tags/first/'),
        (200, '/author/Taylor/'),
    )
    not_in = (
        '/',
        '/blog/',
    )
    with (
        run_preview(run_start) as base_url,
        niquests.Session() as session,
    ):
        for status, url in urls:
            response = http_get(base_url + url, session=session)
            assert response.status_code == status, url

        for url in not_in:
            response = http_get(base_url + url, session=session)
            assert response.status_code == success, url
            assert response.text is not None
            assert 'Example Post' not in response.text


def test_preview_when_static_folder_does_not_exist(
    run_start: CliRunner,
) -> None:
    static_path = Path('static')
    for file_in_dir in static_path.iterdir():
        file_in_dir.unlink()

    static_path.rmdir()

    assert static_path.exists() is False

    success = 200
    with run_preview(run_start) as base_url:
        assert static_path.exists() is False
        response = http_get(base_url)
        assert response.status_code == success, base_url


def test_static_handler(run_start: CliRunner) -> None:  # noqa: ARG001
    event = threading.Event()
    static_path = Path('static')
    static_handler = preview_module.StaticHandler(
        event,
        static_path,
        minify_css_dir=static_path,
        minify_js_dir=static_path,
    )

    # Add new file to minify
    new_css = 'body { background-color: aqua;}'
    new_css_path = static_path / 'new.css'
    atomic_write(new_css_path, new_css)

    css_file_event = FileCreatedEvent(
        str(new_css_path),
        '',
        is_synthetic=True,
    )
    static_handler.on_created(css_file_event)
    assert event.is_set()
    event.clear()

    new_js = 'document.getElementByTag("body")'
    new_js_path = Path('static') / 'new.js'
    atomic_write(new_js_path, new_js)
    js_file_event = FileModifiedEvent(
        str(new_js_path),
        '',
        is_synthetic=True,
    )
    static_handler.on_modified(js_file_event)
    assert event.is_set()
    event.clear()
    # Verify exit early when .js file event but no changes
    static_handler.on_modified(js_file_event)
    assert not event.is_set()

    moved_dir_event = DirMovedEvent(
        str(new_js_path),
        '',
        is_synthetic=True,
    )
    static_handler.on_moved(moved_dir_event)
    assert not event.is_set()

    created_dir_event = DirCreatedEvent(
        str(new_js_path),
        '',
        is_synthetic=True,
    )
    static_handler.dispatch(created_dir_event)
    assert not event.is_set()

    # Test SVG file
    new_svg_path = Path('static') / 'new.svg'
    new_svg_path.touch()
    svg_file_event = FileModifiedEvent(
        str(new_svg_path),
        '',
        is_synthetic=True,
    )
    static_handler.on_modified(svg_file_event)
    assert not event.is_set()

    deleted_dir_event = DirDeletedEvent(
        str(new_js_path),
        '',
        is_synthetic=True,
    )
    static_handler.on_deleted(deleted_dir_event)
    assert not event.is_set()

    new_js_path.unlink()
    deleted_file_event = FileDeletedEvent(
        str(new_js_path),
        '',
        is_synthetic=True,
    )
    static_handler.on_deleted(deleted_file_event)
    assert event.is_set()
    event.clear()

    # minified file
    new_css = 'body{background-color:aqua}'
    new_css_path = static_path / 'new.min.css'
    atomic_write(new_css_path, new_css)

    css_file_event = FileCreatedEvent(
        str(new_css_path),
        '',
        is_synthetic=True,
    )
    static_handler.on_created(css_file_event)
    assert not event.is_set()

    # delete file without minified file existing
    new_css_path = static_path / 'deleted.css'
    css_deleted_event = FileDeletedEvent(
        str(new_css_path),
        '',
        is_synthetic=True,
    )
    static_handler.on_deleted(css_deleted_event)
    assert not event.is_set()


def test_posts_handler(run_start: CliRunner, flask_app: Flask) -> None:  # noqa: ARG001
    event = threading.Event()
    posts_handler = preview_module.PostHandler(event, flask_app)

    # Add non .md file
    non_md_path = Path('posts') / 'not_markdown.txt'
    atomic_write(non_md_path, 'This is not markdown.')

    new_file_event = FileCreatedEvent(
        str(non_md_path),
        '',
        is_synthetic=True,
    )
    posts_handler.on_created(new_file_event)
    assert not event.is_set()

    posts_path = Path('posts')
    new_dir_event = DirCreatedEvent(str(posts_path), '', is_synthetic=True)
    posts_handler.on_created(new_dir_event)
    assert not event.is_set()

    moved_dir_event = DirMovedEvent(str(posts_path), '', is_synthetic=True)
    posts_handler.on_moved(moved_dir_event)
    assert not event.is_set()

    post_path = Path('posts') / 'deleted.md'
    # FileCreatedEvent but post doesn't exist
    post_created_event = FileCreatedEvent(
        str(post_path),
        '',
        is_synthetic=True,
    )
    posts_handler.on_created(post_created_event)

    post_deleted_event = FileDeletedEvent(
        str(post_path),
        '',
        is_synthetic=True,
    )
    posts_handler.on_deleted(post_deleted_event)
    assert event.is_set()




def test_posts_handler_double_event(flask_app: Flask) -> None:
    # Simulate when editor triggers created and modified events
    refresh_event = threading.Event()
    handler = preview_module.PostHandler(refresh_event, flask_app)
    example_path = Path('posts') / 'example.md'
    copy_path = Path('posts') / 'copy.md'
    shutil.copy(example_path, copy_path)

    # First call: Processes normally
    handler.on_created(
        FileCreatedEvent(str(copy_path), '', is_synthetic=True),
    )
    assert refresh_event.is_set()
    refresh_event.clear()

    # Since the file has not changed it will not trigger a refresh
    handler.on_modified(
        FileModifiedEvent(str(copy_path), '', is_synthetic=True),
    )
    assert not refresh_event.is_set()


def test_favicon(run_start: CliRunner) -> None:
    url = '/static/favicon.svg'
    success = 200
    with run_preview(run_start) as base_url:
        response = http_get(base_url + url)
    assert response.status_code == success, url
    assert response.headers['Content-Type'] == 'image/svg+xml; charset=utf-8'
    assert response.content is not None
    assert len(response.content) > 0
    svg_content = (Path('static') / 'favicon.svg').read_bytes()
    assert response.content == svg_content


def test_sse(run_start: CliRunner) -> None:
    layout_path = Path('templates') / '_layout.html'
    contents = layout_path.read_text()

    expected_js = 'sse.onmessage'
    assert expected_js in contents

    def in_thread(
        start_event: threading.Event,
        end_event: threading.Event,
        url: str,
        changes: list[str],
    ) -> None:
        start_event.set()
        with niquests.get(
            url,
            stream=True,
            timeout=30,
        ) as response:
            for line in response.iter_lines():  # pragma: no branch
                if line:
                    data = line.decode('utf-8')
                    changes.append(data)
                    start_event.clear()
                    if len(changes) >= 2:  # noqa: PLR2004
                        break

        end_event.set()

    changes: list[str] = []
    started = threading.Event()
    ended = threading.Event()
    with run_preview(run_start) as base_url:
        response = http_get(base_url)
        assert response.text is not None
        assert expected_js in response.text

        thread = threading.Thread(
            target=in_thread,
            args=(started, ended, base_url + '/changes', changes),
            daemon=True,
        )
        thread.start()

        started.wait(timeout=10)

        # Trigger timeout waiting for event to be set in SSE handler
        time.sleep(1.1)

        # Trigger two events
        set_example_contents('Different1.')
        start_time = int(time.time())
        wait_s = 10
        while (
            started.is_set()
            and (int(time.time()) - start_time) < wait_s
        ):  # pragma: no branch
            time.sleep(0.1)  # pragma: no cover

        set_example_contents('Different2.')
        ended.wait(timeout=10)
    assert changes == ['data: refresh', 'data: refresh']


def test_webserver_will_be_restarted(run_start: CliRunner) -> None:
    # everytime the webserver is created it will be added to webservers
    webservers: list[BaseWSGIServer] = []

    with (
        run_preview(run_start, webserver_collector=webservers) as base_url,
        niquests.Session() as session,
    ):
        response = http_get(base_url, session=session)
        assert response.status_code == 200  # noqa: PLR2004

        assert len(webservers) == 1
        first_server = webservers[0]
        first_server.shutdown()

        timeout_s = 5.0
        start_time = time.time()
        while len(webservers) < 2:  # noqa: PLR2004
            if time.time() - start_time > timeout_s:  # pragma: no branch
                break  # pragma: no cover
            time.sleep(0.1)

        # The main thread should have called create_webserver again
        assert len(webservers) == 2  # noqa: PLR2004

        # Verify the new server is up and responding
        response = http_get(base_url, session=session)
        assert response.status_code == 200  # noqa: PLR2004


def test_preview_with_port(run_start: CliRunner, unused_port: int) -> None:
    args = ['--port', str(unused_port)]
    with run_preview(run_start, args) as base_url:
        assert base_url == f'http://[::1]:{unused_port}'
        response = http_get(base_url)
        assert response.status_code == 200  # noqa: PLR2004


def test_preview_new_template(run_start: CliRunner) -> None:
    url = '/blog/'
    with (
        run_preview(run_start) as base_url,
        niquests.Session() as session,
    ):
        response = http_get(base_url + url, session=session)
        assert response.status_code == 200, url  # noqa: PLR2004
        before = response.text
        assert before is not None
        assert '<h1>All Posts</h1>' in before
        assert '<h1>All New</h1>' not in before

        template_path = Path('templates') / 'all_posts.html'
        # simulate how most people create a new file
        template_path.touch()
        # ensure event for empty file has been processed
        # otherwise when it checks the size the file on disk
        # has already been modified
        time.sleep(0.2)

        # don't use the empty file
        response = http_get(base_url + url, session=session)
        assert response.status_code == 200, url  # noqa: PLR2004
        before = response.text
        assert before is not None
        assert '<h1>All Posts</h1>' in before
        assert '<h1>All New</h1>' not in before

        contents = '''
{% extends "_layout.html" %}

{% block title %}Posts{% endblock title %}

{% block content %}
  <article>
  <h1>All New</h1>

  {% for post in posts %}
    {% with show_text=False, loop_state=loop %}
      {% include "_list.html" %}
    {% endwith %}
  {% endfor %}
  </article>
{% endblock content %}
'''
        atomic_write(template_path, contents)
        # Ensure webserver did not reload
        read_timeout = False
        after = before
        max_attempts = 20
        attempts = 1

        while after == before and attempts < max_attempts:
            try:
                response = http_get(base_url + url, session=session)
            except (
                niquests.exceptions.ChunkedEncodingError,
                niquests.exceptions.ConnectionError,
                niquests.exceptions.ReadTimeout,
            ):  # pragma: no cover
                # happens during restart
                read_timeout = True
                break
            else:
                assert response.text is not None
                after = response.text

            attempts += 1

        assert read_timeout is False, 'Preview did reload.'
        assert response.status_code == 200, url  # noqa: PLR2004
        assert after is not None
        assert '<h1>All Posts</h1>' not in after
        assert '<h1>All New</h1>' in after


def test_preview_delete_template(run_start: CliRunner) -> None:
    url = '/blog/'
    template_path = Path('templates') / 'all_posts.html'
    contents = '''
{% extends "_layout.html" %}

{% block title %}Posts{% endblock title %}

{% block content %}
  <article>
  <h1>All New</h1>

  {% for post in posts %}
    {% with show_text=False, loop_state=loop %}
      {% include "_list.html" %}
    {% endwith %}
  {% endfor %}
  </article>
{% endblock content %}
'''
    atomic_write(template_path, contents)
    with (
        run_preview(run_start) as base_url,
        niquests.Session() as session,
    ):
        response = http_get(base_url + url, session=session)
        assert response.status_code == 200, url  # noqa: PLR2004
        before = response.text
        assert before is not None

        template_path.unlink()

        # Ensure webserver did not reload
        read_timeout = False
        after = before
        max_attempts = 20
        attempts = 1

        while after == before and attempts < max_attempts:
            try:
                response = http_get(base_url + url, session=session)
            except (
                niquests.exceptions.ChunkedEncodingError,
                niquests.exceptions.ConnectionError,
                niquests.exceptions.ReadTimeout,
            ):  # pragma: no cover
                # happens during restart
                read_timeout = True
                break
            else:
                assert response.text is not None
                after = response.text

            attempts += 1

        assert read_timeout is False, 'Preview did reload.'
        assert response.status_code == 200, url  # noqa: PLR2004
        assert after is not None
        assert '<h1>All Posts</h1>' in after
        assert '<h1>All New</h1>' not in after


def test_preview_when_template_folder_does_not_exist(
    run_start: CliRunner,
) -> None:
    template_path = Path('templates')
    for file_in_dir in template_path.iterdir():
        file_in_dir.unlink()

    template_path.rmdir()

    assert template_path.exists() is False

    success = 200
    with run_preview(run_start) as base_url:
        assert template_path.exists() is False
        response = http_get(base_url)
        assert response.status_code == success, base_url


def test_preview_move_post(run_start: CliRunner) -> None:
    old_path = Path('posts') / 'example.md'
    new_path = Path('posts') / 'moved.md'

    old_url = '/2014/10/30/example/'
    new_url = '/2014/10/30/moved/'
    with (
        run_preview(run_start) as base_url,
        niquests.Session() as session,
    ):
        response = http_get(base_url + old_url, session=session)
        assert response.status_code == 200, old_url  # noqa: PLR2004
        response = http_get(base_url + new_url, session=session)
        assert response.status_code == 404, new_url  # noqa: PLR2004

        shutil.move(old_path, new_path)
        time.sleep(0.2)

        response = http_get(base_url + new_url, session=session)
        assert response.status_code == 200, new_url  # noqa: PLR2004
        response = http_get(base_url + old_url, session=session)
        assert response.status_code == 404, old_url  # noqa: PLR2004

        shutil.move(new_path, old_path)
        time.sleep(0.2)

        response = http_get(base_url + old_url, session=session)
        assert response.status_code == 200, old_url  # noqa: PLR2004
        response = http_get(base_url + new_url, session=session)
        assert response.status_code == 404, new_url  # noqa: PLR2004

        shutil.move(old_path, new_path)
        time.sleep(0.2)

        response = http_get(base_url + new_url, session=session)
        assert response.status_code == 200, new_url  # noqa: PLR2004
        response = http_get(base_url + old_url, session=session)
        assert response.status_code == 404, old_url  # noqa: PLR2004


def test_preview_delete_post(run_start: CliRunner) -> None:
    post_path = Path('posts') / 'example.md'
    post_url = '/2014/10/30/example/'
    with (
        run_preview(run_start) as base_url,
        niquests.Session() as session,
    ):
        post_path.unlink()
        time.sleep(0.2)

        response = http_get(base_url + post_url, session=session)
        assert response.status_code == 404  # noqa: PLR2004


def test_preview_date_changes(run_start: CliRunner) -> None:
    post_path = Path('posts') / 'example.md'

    old_url = '/2014/10/30/example/'
    new_url = '/2026/04/17/example/'

    with (
        run_preview(run_start) as base_url,
        niquests.Session() as session,
    ):
        # verify the old URL works initially
        response = http_get(base_url + old_url, session=session)
        assert response.status_code == 200  # noqa: PLR2004
        assert response.text is not None
        assert 'Example Post' in response.text

        # new_url is 404
        response = http_get(base_url + new_url, session=session)
        assert response.status_code == 404  # noqa: PLR2004

        # change date
        new_contents = post_path.read_text().replace(
            'published: 2014-10-30',
            'published: 2026-04-17',
        )
        atomic_write(post_path, new_contents)

        max_attempts = 20
        success = False
        for _ in range(max_attempts):  # pragma: no branch
            try:
                old_resp = http_get(base_url + old_url, session=session)
                new_resp = http_get(base_url + new_url, session=session)

                if (
                    old_resp.status_code == 404  # noqa: PLR2004
                    and new_resp.status_code == 200  # noqa: PLR2004
                ):
                    assert new_resp.text is not None
                    assert 'Example Post' in new_resp.text
                    success = True
                    break
            except (
                niquests.exceptions.ConnectionError,
                niquests.exceptions.ReadTimeout,
            ):  # pragma: no cover
                break
            time.sleep(0.1)  # pragma: no cover

        assert success, f'URL did not update from {old_url} to {new_url}.'

# Change log

## [7.0.0] - 
### Added
- Works with Flask-FlatPages 0.9.0
- Show drafts without published on list pages during `htmd preview --drafts`
- `htmd preview` will show draft build posts without `--drafts`
    - The UUID will not change on `htmd build`.
- `htmd preview` will set UUIDs for new draft build posts
- `htmd preview` will populate password field for protected posts
- Add `--minify-css/--no-minify-css` and `--minify-js/--no-minify-js` to `html preview` and `html build`.
- Support markdown extensions to load in config.toml under `[markdown]` section with key `extensions`
- Add config `[posts]` `all_posts_path` to set `posts.all_posts` URL
- Add config `[posts]` `url_prefix` to set prefix for all `posts.*` URLS
- Add `static/htmd.css` and `static/htmd.js` to add a fragment link next to headings
- Add search with [Pagefind](https://pagefind.app/) to `htmd build` and `htmd preview`
- Support posts and pages in sub directories
- Support [cusdis](https://cusdis.com/) comments
- Visit a random unvisited post
- Include all non CSS and non JS static files automatically
- Redirects specified in `[redirects]`
- Homepage will always be included in the build
- Use post `image` metadata in `_list.html` and `post.html` templates
- Preserve build files in `keep_files` under `[build]`
- Add config `[posts.feed]` to control Atom feed content
    - `full_text` to set if the feed includes full post content
    - `truncate_limit` to set the character limit when `full_text` is false
### Changed
- Improve Atom feed
    - Use fully qualified URLs
    - Unique feed id
    - Add <published>
    - Remove <generator>
- Added `_hash` post metadata field
- Set post dates when `htmd preview` is run
- Show date on post page when there is no author
- Show drafts without published during `htmd preview --drafts`
    - Date in URL will be the current date
- Instead of one combined file with every CSS file each .css file will be added to the template
- Instead of one combined file with every JavaScript file each .js file will be added to the template
- Add limit argument to `truncate_post_html` template function with default 255
- Use static filename in templates (don't need `.min` unless it is in the filename in static directory)
    - If minify is enabled file will be minified and `.min` will be added to build files
### Fixed
- Protected post subtitles are encrypted
- Hide protected post data on list pages
- Only update post updated if there are changes
- Prevent preview from locking up from waiting forever in SSE handler
- Prevent `truncate_post_html` from adding additional whitespace
### Breaking
- Anchor elements in templates need to update `url_for` argument
    - `index` -> `main.index`
    - `pygments_css` -> `main.pygments_css`
    - `all_posts` -> `posts.all_posts`
    - `all_tags` -> `posts.all_tags`
    - `author` -> `posts.author`
    - `day_view` -> `posts.day_view`
    - `feed` -> `posts.feed`
    - `month_view` -> `posts.month_view`
    - `post` -> `posts.post`
    - `tag` -> `posts.tag`
    - `year_view` -> `posts.year_view`
- Remove `INCLUDE_CSS`
- Remove `INCLUDE_JS`
- Remove `combined.min.css` and `combined.min.js` from static directory
- Add `[static.minify_css]` to minify CSS files
- Add `[static.minify_js]` to minify JavaScript files
- Use `[posts.author]` config section instead of `[author]`
- `_list.html` needs `loop_state`

## [6.1.0] - 2025-12-20
### Added
- Posts can now be password protected
- During `htmd preview` the page will refresh when files change
- `active` is available for every page
### Changed
- Run `html preview` on `::1` instead of `127.0.0.1` by default

## [6.0.0] - 2025-12-06
### Added
- `pip install htmd[dev]` to install development dependencies
- Use default author when no author in post
- `htmd preview` will re-create combined.min.css and combined.min.js for new files
- `htmd preview` will refresh posts when modified and verify posts
- Support for Python 3.13 and 3.14
- A default favicon
### Changed
- Improve post template when there are no tags
- Use flexbox for nav and footer
- Refactor Flask app and not require importlib.reload()
- Only include static files in build if they have a link
- Use stderr for errors and `htmd verify` validation
### Fixed
- Fix `htmd preview` when static directory is not the default
- Fix `set_post_metadata()` field check
- Fix post date format in _list.html template
- Fix published date in post.html template
### Breaking
- Dropped support for Python 3.11, 3.12

## [5.0.0] - 2024-02-09
### Added
- `python -m htmd` will now work
- `styles` block in `_layout.html` template
- `scripts` block in `_layout.html` template
- draft: build to add draft to build
- `preview --drafts` to view site as if all drafts are published
### Changed
- Ignore Frozen-Flask MissingURLGeneratorWarning
- `htmd preview` will reload when static files change
- Drafts will be served with /draft/ URL prefix
### Fixed
- `htmd preview` will only serve pages
- `htmd preview` will show 404 for authors that don't exist
- build draft without published
- errors when a config folder did not exist

## [4.0.0] - 2024-01-27
### Added
- Set post time on build
- Add published or updated on build
- Draft posts
- Build all pages instead of just pages that are linked to from the site
### Changed
- `tags` sent to all_tags.html is now a dict
- Hide Python warnings when using `htmd`
### Fixed
- Atom feed URL
- Using wheel without installing

## [3.0.0] - 2023-12-08
### Added
- Use toml for the config file
- `htmd` will work from child directories in the project
### Removed
- Dropped support for Python 3.10

## [2.0.3] - 2023-12-08
### Added
- `--version` option

## [2.0.2] - 2023-12-08
### Added
- Use only pyproject.toml
### Removed
- `__init__.py` files in example_site

## [2.0.1] - 2023-12-07
### Added
- Python 3.12 support
### Fixed
- Remove deprecation warnings

## [2.0.0] - 2022-03-19
### Added
- Python 3 support
- --all-templates option for `htmd start`
- templates command
- 404 page
- tests

## [1.5.0] - 2015-02-16
### Added
- setting MINIFY_HTML to minify resulting HTML
- setting PRETTY_HTML to fix indentation of resulting HTML
### Fixed
- SITE_NAME bug in og:site_name

## [1.4.0] - 2015-02-15
### Added
- tag class to tag links
- option to prevent minification of JS, CSS, and HTML
- pygments stylesheet
- default styles for Markdown elements

## [1.3.0] - 2015-02-15
### Added
- option to show the beginning of the post in lists.
### Removed
- default links styles for posts in lists.

## [1.2.1] - 2015-02-12
### Added
- option to show the beginning of the post in lists.

### Removed
- default links styles for posts in lists.

## [1.2.0] - 2015-02-12
### Changed
- getting install_requires from requirements.txt

## [1.1.0] - 2015-02-01
### Changed
- `.js` files in the static directory are combined and minified and combined.min.js is used in `_layout.html`
- `.css` files in the static directory are combined and minified and combined.`min.css` is used in `_layout.html`

## [1.0.0] - 2015-01-31
### Added
- posts are sorted
- routes for tags and authors
- tags are sized based on number of times used
- custom meta tags and use in templates
- override templates
- separate folders for posts (think blog) and pages (think about, contact)
- Atom feed for all posts
- multiple author support

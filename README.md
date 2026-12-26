<picture>
  <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/chocs-cat/catkit/master/docs/logo-dark.svg">
  <img alt="catkit" src="https://raw.githubusercontent.com/chocs-cat/catkit/master/docs/logo-light.svg" height="64">
</picture>

catkit holds the Python code shared by the chocs-cat command-line tools, such as
[tack](https://github.com/chocs-cat/tack) and
[corral](https://github.com/chocs-cat/corral). It is made for those tools rather
than for general use.

It is at an early stage: the package is still empty. The first code planned for
it is what tack and corral use to look for a new release and upgrade
themselves.

## Development

Needs [uv](https://docs.astral.sh/uv/) and Python 3.11 or later:

```bash
uv sync
make check
```

`make check` runs ruff, ty and the tests, as CI does. The package on PyPI will be
`chocs-catkit`, imported as `chocs_catkit`; `catkit` there is an unrelated
project.

## License

MIT; see [LICENSE](LICENSE).

"""What the tools that depend on the package rely on."""

from importlib import metadata, resources


def test_it_has_no_runtime_dependencies():
    # Each one would become another resource in every tool's Homebrew formula.
    assert metadata.requires("chocs-catkit") is None


def test_it_ships_its_types():
    assert resources.files("chocs_catkit").joinpath("py.typed").is_file()

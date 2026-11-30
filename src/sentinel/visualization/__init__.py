"""Publication-oriented figures generated from stored Sentinel evidence."""


def generate_figures(*args, **kwargs):
    """Load the optional Matplotlib implementation only when figures are requested."""
    from .generate import generate_figures as implementation

    return implementation(*args, **kwargs)


__all__ = ["generate_figures"]

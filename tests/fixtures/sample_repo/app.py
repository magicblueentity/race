from helpers import format_name

MAIN_VALUE = 42


def greet(name):
    """Greet a user."""
    return format_name(name)


if __name__ == "__main__":
    print(greet("world"))

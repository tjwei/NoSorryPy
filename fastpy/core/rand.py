"""What the module `random` does, for compiled code (rt_obj.c, n_rand_ok and obj_rand).

    randrange(a, b), randint(a, b - 1)   a + the first of the numbers getrandbits(k), where k is the number of bits of b - a, that is below b - a
    uniform(a, b)                        a + (b - a) * random()

These are the definitions in random.py.  They hold for a call as long as nobody has replaced one of the functions: that is tested before each call, and else Python does it.
The numbers come from the same generator, so they are the same, also those that Python code asks for later."""
import types

KINDS = {"randrange": 0, "randint": 1, "random": 2, "uniform": 3}
STEPS = "randrange", "randint", "uniform", "_randbelow", "_randbelow_with_getrandbits"


def known(name):
    """(class, function, getrandbits, random) that the call of random.<name> means, or () if the class is not that of the standard library"""
    import _random
    import random
    c = random.Random
    own = vars(c)
    for x in STEPS:
        f = own.get(x)
        if type(f) is not types.FunctionType or f.__code__.co_filename != random.__file__ or f.__code__.co_name != ("_randbelow_with_getrandbits" if x == "_randbelow" else x):
            return ()
    base = vars(_random.Random)
    if "getrandbits" in own or "random" in own or c.__mro__[1:2] != (_random.Random,):
        return ()
    return c, own.get(name, base["random"]), base["getrandbits"], base["random"]

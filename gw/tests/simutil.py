"""Simulation helpers shared by the gateware tests."""
from migen import Memory, Signal


def fragment_for_sim(top):
    """migen's simulator cannot lower a memory write port without dat_r (LiteX FIFOs have one): give each a dummy and
    return the fragment (get_fragment may be called only once, so pass this to run_simulation instead of the module)."""
    frag = top.get_fragment()
    for sp in frag.specials:
        if isinstance(sp, Memory):
            for port in sp.ports:
                if port.dat_r is None:
                    port.dat_r = Signal(sp.width)
    return frag

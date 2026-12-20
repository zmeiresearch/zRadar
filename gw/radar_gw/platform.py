"""LiteX platforms: the i9 on the radar carrier, and the i9 on Colorlight's own extension board (bring-up step -1, G0/G2 tests).

Module-internal resources (25 MHz oscillator, module LED, SPI flash, SDRAM, both RGMII PHYs) are taken from the pinned
litex-boards colorlight_i5 platform (board i9, rev 7.2). Its extension-board pins are NOT used on the carrier: they collide with
carrier nets (stock 'serial' J17/H18 = AFE D8_P / D7_N, 'cpu_reset_n' K18 = PG_ALL).
Carrier pins come from carrier_pins.py, generated from the carrier netlist (gw/gen_pins.py).

Pin rules (design/CARRIER_DESIGN_INPUT.md, MEZZ_INTERFACE.md §4d, I9_SODIMM_ASSIGN.md):
- single-ended LVCMOS33 (bank VCCIO 3.3 V, measured on the i5 board 2026-12-18), outputs SLEWRATE=SLOW, DRIVE=4;
- slot pins and inputs PULLMODE=NONE (external pulls everywhere; the FPGA's default pull-down would fight them);
- AFE lanes and SYSCLK25 are LVDS inputs on the true ball with DIFFRESISTOR=100; INVERTED_LANES lists the pairs routed with _P
  on the complement ball (invert the data in gateware).
"""
from litex.build.generic_platform import IOStandard, Misc, Pins, Subsignal
from litex.build.lattice import LatticeECP5Platform
from litex_boards.platforms import colorlight_i5

from . import carrier_pins as cp

MODULE_RESOURCES = ("clk25", "user_led_n", "spiflash", "sdram_clock", "sdram", "eth_clocks", "eth")


def _module_io():
    return [r for r in colorlight_i5._io_v7_2 if r[0] in MODULE_RESOURCES]


def _b(net):
    return cp.SINGLE[net][0]


_OUT = (IOStandard("LVCMOS33"), Misc("SLEWRATE=SLOW"), Misc("DRIVE=4"))
# Inputs: no internal pull. The ECP5 LVCMOS default is a 30-150 uA pull-down, which would pull PG_ALL (100 k pull-up R815) low
# and load the button's 10 k pull-up to ~1.8 V; the UART RX is driven by the FT2232H.
_IN = (IOStandard("LVCMOS33"), Misc("PULLMODE=NONE"))


def _slot(n):
    j = f"J{n}."
    return (f"slot", n,
            Subsignal("sclk", Pins(_b(j + "SPI_SCLK"))),
            Subsignal("mosi", Pins(_b(j + "SPI_MOSI"))),
            Subsignal("miso", Pins(_b(j + "SPI_MISO"))),
            Subsignal("cs0_n", Pins(_b(j + "SPI_CS0_N"))),
            Subsignal("cs1_n", Pins(_b(j + "SPI_CS1_N"))),
            Subsignal("gpio", Pins(" ".join(_b(f"{j}GPIO{i}") for i in range(6)))),
            Subsignal("scl", Pins(_b(j + "I2C_SCL"))),
            Subsignal("sda", Pins(_b(j + "I2C_SDA"))),
            Subsignal("pgood", Pins(_b(j + "PGOOD"))),
            Subsignal("prsnt_n", Pins(_b(j + "PRSNT_N"))),
            IOStandard("LVCMOS33"), Misc("SLEWRATE=SLOW"), Misc("DRIVE=4"), Misc("PULLMODE=NONE"))


def _lvds(base):
    return Pins(cp.LVDS[base]["true_ball"])


_LVDS_IN = (IOStandard("LVDS"), Misc("DIFFRESISTOR=100"))

CARRIER_IO = [
    ("serial", 0, Subsignal("tx", Pins(_b("UART_TX"))), Subsignal("rx", Pins(_b("UART_RX"))), *_IN),
    ("user_led", 0, Pins(_b("FPGA_LED0")), *_OUT),
    ("user_led", 1, Pins(_b("FPGA_LED1")), *_OUT),
    ("btn_reset_n", 0, Pins(_b("FPGA_BTN_RESET_N")), *_IN),
    ("pg_all", 0, Pins(_b("PG_ALL")), *_IN),
    # TPS62913 EN/SYNC through the open-drain 74LVC1G07: LOW for >= 10 us SHUTS DOWN the bucks that feed the i9 itself.
    ("sync_tps", 0, Pins(_b("SYNC_TPS")), *_OUT),
    ("sync_6v5", 0, Pins(_b("SYNC_6V5")), *_OUT),
    ("ad9508_reset_n", 0, Pins(_b("AD9508_RESET_FPGA_N")), *_OUT),
    ("ad9508_sync_n", 0, Pins(_b("AD9508_SYNC_N")), *_OUT, Misc("PULLMODE=NONE")),  # open-drain, released
    ("eth_led", 0, Subsignal("led0", Pins(_b("ETH1_LED0"))), Subsignal("led1", Pins(_b("ETH1_LED1"))), *_OUT),
    ("eth_led", 1, Subsignal("led0", Pins(_b("ETH2_LED0"))), Subsignal("led1", Pins(_b("ETH2_LED1"))), *_OUT),
    ("afe_ctrl", 0,
        Subsignal("sclk", Pins(_b("AFE.SCLK"))), Subsignal("sdata", Pins(_b("AFE.SDATA"))), Subsignal("sen", Pins(_b("AFE.SEN"))),
        Subsignal("sdout", Pins(_b("AFE.SDOUT"))), Subsignal("reset", Pins(_b("AFE.RESET"))), Subsignal("pdn", Pins(_b("AFE.PDN"))),
        *_OUT),
    ("afe_lvds", 0,
        Subsignal("d", Pins(" ".join(cp.LVDS[f"AFE.D{i}"]["true_ball"] for i in range(1, 9)))),
        Subsignal("fclk", _lvds("AFE.FCLK")),
        Subsignal("dclk", _lvds("AFE.DCLK")),
        *_LVDS_IN),
    ("sysclk25", 0, _lvds("SYSCLK25"), *_LVDS_IN),
    ("trig", 0, Subsignal("i", Pins(_b("TRIG_IN"))), Subsignal("o", Pins(_b("TRIG_OUT"))), *_OUT),
    ("spare_clk", 0, Pins(_b("SPARE_CLK_P")), *_IN),
    ("spare_gpll", 0, _lvds("SPARE_GPLL"), *_LVDS_IN),
] + [_slot(n) for n in (1, 2, 3)]

# AFE lanes routed with _P on the complement ball (d[i] index 0..7 = D1..D8): invert in gateware.
INVERTED_LANES = tuple(i for i in range(8) if cp.LVDS[f"AFE.D{i + 1}"]["inverted"])
FCLK_INVERTED = cp.LVDS["AFE.FCLK"]["inverted"]

# Colorlight extension board: UART through its USB bridge. Two variants are known from litex-boards: 'serial' J17/H18 (i5 ext board,
# documented by smunaut; confirmed on the owner's i5 board 2026-12-18) and 'serialx' E5/F4 (i9 v7.2 notes).
EXTBOARD_UARTS = {
    "serial": ("serial", 0, Subsignal("tx", Pins("J17")), Subsignal("rx", Pins("H18")), IOStandard("LVCMOS33")),
    "serialx": ("serial", 0, Subsignal("tx", Pins("E5")), Subsignal("rx", Pins("F4")), IOStandard("LVCMOS33")),
}

# Magjack LEDs wired by the owner to the i5 board's P2 on the carrier's balls (M18 = SODIMM 79 = P2 std 26, N18 = 77 = P2 std 23;
# 330 ohm, cathodes to GND), so the same gateware drives them on both boards. ETH1 only (the jack on P1).
EXTBOARD_IO = [
    ("eth_led", 0, Subsignal("led0", Pins(_b("ETH1_LED0"))), Subsignal("led1", Pins(_b("ETH1_LED1"))), *_OUT),
]


class Platform(LatticeECP5Platform):
    default_clk_name = "clk25"
    default_clk_period = 1e9 / 25e6

    def __init__(self, variant="carrier", ext_uart="serial", toolchain="trellis"):
        assert variant in ("carrier", "extboard"), variant
        self.variant = variant
        io = _module_io() + (CARRIER_IO if variant == "carrier" else [EXTBOARD_UARTS[ext_uart]] + EXTBOARD_IO)
        LatticeECP5Platform.__init__(self, "LFE5U-45F-6BG381C", io, toolchain=toolchain)

    def do_finalize(self, fragment):
        LatticeECP5Platform.do_finalize(self, fragment)
        self.add_period_constraint(self.lookup_request("clk25", loose=True), 1e9 / 25e6)
        self.add_period_constraint(self.lookup_request("sysclk25", loose=True), 1e9 / 25e6)   # AD9508 OUT2 (ref domain)
        self.add_period_constraint(self.lookup_request("afe_lvds:dclk", loose=True), 1e9 / 150e6)   # AFE DCLK, 6 x 25 MHz
        for i in (0, 1):
            self.add_period_constraint(self.lookup_request("eth_clocks:rx", i, loose=True), 1e9 / 125e6)

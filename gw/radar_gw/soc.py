"""Radar carrier SoC (no CPU): the PC reads and writes the registers over UARTbone (G0), later Etherbone (G2).

Clock domains: 'sys' from the i9's own 25 MHz oscillator (P3) through the ECP5 PLL. It keeps running while the AD9508 is in reset
(SYSCLK25 stops for >= 20 ms then, design/CARRIER_BRINGUP.md §5). The ADC domain (AFE DCLK/FCLK) comes with G3.

Fixed levels on the carrier, driven by every bitstream (design/CARRIER_DESIGN_INPUT.md §3, rev 0.4.28 / 0.4.34):
- SYNC_TPS high and SYNC_6V5 low (the bucks on their own oscillators) until the PC enables the 2.000 MHz sync (G1, clocking.py),
  and again whenever SYSCLK25 is missing. SYNC_TPS never low for >= 10 us: that shuts down the bucks feeding the i9 itself.
- AD9508_RESET_N high except for a pulse requested by the PC; AD9508_SYNC_N released.
- Slot pins, AFE control and LVDS are not used before G3/G5 and stay unconfigured: the same state as during FPGA configuration,
  which the mezzanine pulls are designed for (MEZZ_INTERFACE.md §4d).
"""
from migen import ClockDomain, If, Signal, TSTriple
from litex.gen import LiteXModule
from litex.soc.cores.clock import ECP5PLL
from litex.soc.integration.soc_core import SoCMini

from .clocking import F_GEN, BuckSync
from .housekeeping import Housekeeping
from .netcfg import DEFAULT_MAC, NetConfig
from .eth_timing import frontend_tx
from .streamer import UDPStreamer

VARIANT_CODE = {"carrier": 0, "extboard": 1}

LED_STRETCH_S = 0.05   # activity pulse length: one frame lights the LED for 50 ms (visible), back-to-back traffic keeps it on


class ActivityLED(LiteXModule):
    """Drives a magjack LED (high = on) for `stretch` clock cycles after each `trigger` pulse (sys domain)."""

    def __init__(self, pad, trigger, stretch):
        self.count = count = Signal(max=stretch + 1)
        self.sync += If(trigger, count.eq(stretch)).Elif(count != 0, count.eq(count - 1))
        self.comb += pad.eq(count != 0)


class CRG(LiteXModule):
    """sys: module oscillator (always running). ref (carrier only): SYSCLK25 from the AD9508, coherent with the ADC and the
    100 MHz reference; absent during an AD9508 reset, so nothing that must keep running lives there."""

    def __init__(self, platform, sys_clk_freq, with_ref=False, with_eth_tx=False):
        self.cd_sys = ClockDomain()
        self.pll = pll = ECP5PLL()
        clk25 = platform.request("clk25")
        pll.register_clkin(clk25, 25e6)
        pll.create_clkout(self.cd_sys, sys_clk_freq)
        if with_eth_tx:     # RGMII transmit clock from the module oscillator (x5, exact; GbE needs +-100 ppm).
            # Own PLL: 40 + 125 MHz would need a 1000 MHz VCO (ECP5 range 400-800 MHz).
            self.cd_eth_tx_pll = ClockDomain()
            self.eth_pll = epll = ECP5PLL()
            epll.register_clkin(clk25, 25e6)
            epll.create_clkout(self.cd_eth_tx_pll, 125e6, margin=0)
        self.ref_locked = Signal()
        if with_ref:
            self.cd_ref = ClockDomain()
            self.ref_pll = rpll = ECP5PLL()
            rpll.register_clkin(platform.request("sysclk25"), 25e6)
            rpll.create_clkout(self.cd_ref, F_GEN, margin=0)
            self.comb += self.ref_locked.eq(rpll.locked)


class RadarSoC(SoCMini):
    def __init__(self, platform, sys_clk_freq=40e6, uart_baud=115_200, git_hash=0, dirty=0, sim=False, eth_phy=None, eth_ip="192.168.1.50", eth_mac=None, stream_port=5000,
                 eth_tx_pll=False, eth_tx="fe", with_adc=True):
        SoCMini.__init__(self, platform, sys_clk_freq, ident=f"radar carrier gateware ({platform.variant})",
                         ident_version=not sim)
        # fixed CSR page for the housekeeping block: hk_magic is always at 0x800, so the host can recognise the bitstream
        # before it trusts a csr.csv (host/radarhost/board.py HK_MAGIC_ADDR)
        self.csr.add("hk", n=1)
        carrier = platform.variant == "carrier"
        if sim:      # migen simulation (gw/tests): the simulator drives 'sys' and 'ref'; no PLL, no tristate primitives
            self.cd_sys = ClockDomain()
            self.cd_ref = ClockDomain()
            self.ref_locked = ref_locked = Signal()
        else:
            self.crg = CRG(platform, sys_clk_freq, with_ref=carrier, with_eth_tx=eth_tx_pll and eth_phy is not None)
            ref_locked = self.crg.ref_locked
        self.add_uartbone(uart_name="serial", baudrate=uart_baud)

        if carrier:
            # G1: 2.000 MHz buck sync from the ref domain, gated to the idle levels in sys; AD9508 reset pulse
            self.clk = BuckSync(sys_clk_freq, ref_locked, pads_tps=platform.request("sync_tps"),
                                pads_6v5=platform.request("sync_6v5"), pads_ad9508_reset_n=platform.request("ad9508_reset_n"))

        # G5 (carrier): chirp/frame timing in ref, the three mezzanine slots (J1 = RF1, J2 = RF2, J3 = LO)
        self.tim = None
        if carrier and with_adc and not sim:
            from .slots import Slot
            from .timing import ChirpTiming
            self.tim = ChirpTiming()
            for n in (1, 2, 3):
                setattr(self, f"slot{n}", Slot(platform.request("slot", n), sys_clk_freq, self.tim, self.clk.ref_ok))

        # G3 + G4 (carrier only): AFE control, LVDS receiver, decimator, raw capture; the decimated stream feeds the streamer
        adc_source = adc_meta = None
        if carrier and with_adc and not sim:
            from .afe import AFEControl
            from .adc_path import ADCPath
            from .capture import DEPTH
            from litex.soc.integration.soc import SoCRegion
            from .platform import FCLK_INVERTED, INVERTED_LANES
            self.afe = AFEControl(platform.request("afe_ctrl"), sys_clk_freq)
            inv = sum(1 << i for i in INVERTED_LANES) | (int(FCLK_INVERTED) << 8)
            self.adc = ADCPath(platform.request("afe_lvds"), inv, timing=self.tim)
            self.bus.add_slave("rawcap", self.adc.cap.bus,
                               SoCRegion(origin=0x40000000, size=4 * DEPTH * 4, cached=False))
            adc_source, adc_meta = self.adc.source, self.adc.meta

        # G2: Etherbone (register access over UDP 1234) and the UDP streamer on one LiteEth core, 32-bit sys datapath
        # (200 MB/s at 50 MHz, so 40 MB/s of samples leaves margin). eth_phy = LiteX PHY index 0/1 of the module; index 1
        # drives SODIMM 15-35 ('PHY1' in the wuxx pin map), i.e. the carrier's J20 (measured on the i5 board, 2026-12-18).
        if eth_phy is not None and not sim:
            from liteeth.phy.ecp5rgmii import LiteEthPHYRGMII
            # eth_tx_pll: transmit logic on a PLL clock instead of the PHY's receive clock (LiteEth's default reuses the
            # receive clock for both directions); option 3 of the timing study 2026-12-06
            self.ethphy = LiteEthPHYRGMII(clock_pads=platform.request("eth_clocks", eth_phy),
                                          pads=platform.request("eth", eth_phy),
                                          tx_clk=self.crg.cd_eth_tx_pll.clk if eth_tx_pll else None,
                                          # tx_delay=0 as in litex-boards' colorlight_i5 target: the module's B50612D adds
                                          # the RGMII TX clock delay itself; LiteEth's default 2 ns on top breaks transmit
                                          tx_delay=0)
            # board IP and MAC as registers (net_ block, netcfg.py): defaults from the build, changed at run time
            self.net = NetConfig(eth_ip, DEFAULT_MAC if eth_mac is None else eth_mac)
            self.add_etherbone(phy=self.ethphy, ip_address=self.net.ip_address, mac_address=self.net.mac_address,
                               data_width=32)
            if eth_tx == "fe":      # own transmit FIFO + serializer (eth_timing.py; default since 2026-12-25)
                frontend_tx(self.ethcore_etherbone.mac.core)
            elif eth_tx != "stock":
                raise ValueError(f"eth_tx {eth_tx!r}: fe or stock")
            port = self.ethcore_etherbone.udp.crossbar.get_port(stream_port, dw=32)
            self.udp = UDPStreamer(port, src_port=stream_port, data=adc_source, meta=adc_meta)
            # G2: magjack LEDs (J20 on the carrier, the jack wired to P1/P2 on the i5 board): LED0 = frame received, LED1 =
            # frame sent, both at the MAC core's sys-side ports. No link/speed indication (would need the PHY's in-band status
            # or MDIO). eth_led 0 is the ETH1 jack (SODIMM 15-35), whichever LiteX PHY index drives it.
            mac = self.ethcore_etherbone.mac.core
            leds = platform.request("eth_led", 0)
            n = int(LED_STRETCH_S * sys_clk_freq)
            self.eth_led_rx = ActivityLED(leds.led0, mac.source.valid & mac.source.ready & mac.source.last, n)
            self.eth_led_tx = ActivityLED(leds.led1, mac.sink.valid & mac.sink.ready & mac.sink.last, n)

        leds = [platform.request("user_led", i) for i in (0, 1)] if carrier else []
        self.hk = Housekeeping(sys_clk_freq, git_hash=git_hash, dirty=dirty, variant=VARIANT_CODE[platform.variant],
                               leds=leds, module_led_n=platform.request("user_led_n"),
                               btn_n=platform.request("btn_reset_n") if carrier else None,
                               pg_all=platform.request("pg_all") if carrier else None)
        if carrier:
            # Open-drain, released. Only the AD9508's internal 24 kOhm pull-up holds it high (datasheet pin 20), so the pin must
            # be released with PULLMODE=NONE: the ECP5's default 30-150 uA pull-down would hold SYNC low (outputs static).
            sync_n = platform.request("ad9508_sync_n")
            if not sim:
                t = TSTriple()
                self.specials += t.get_tristate(sync_n)
                self.comb += [t.oe.eq(0), t.o.eq(0)]

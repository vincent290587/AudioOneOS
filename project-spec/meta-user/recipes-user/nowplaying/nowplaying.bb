SUMMARY = "Now-playing screen on the SPI TFT (IO cape J6)"
DESCRIPTION = "Shows the source, album art, title and progress on a \
320x240 ILI9341 with XPT2046 touch (plus touch controls) or a 240x240 \
ST7789V3, from audiolib's status and shairport-sync's metadata. Also the \
ST7789's init sequence for the kernel's panel-mipi-dbi driver."
LICENSE = "MIT"
LIC_FILES_CHKSUM = "file://${COMMON_LICENSE_DIR}/MIT;md5=0835ade698e0bcf8506ecda2f7b4f302"

SRC_URI = "file://nowplaying \
           file://nowplaying.conf \
           file://nowplaying.init \
          "

S = "${WORKDIR}"

inherit update-rc.d

INITSCRIPT_NAME = "nowplaying"
# after audiolib (97)
INITSCRIPT_PARAMS = "defaults 98 4"

do_install() {
    install -d ${D}${bindir} ${D}${sysconfdir}/init.d
    install -m 0755 ${S}/nowplaying ${D}${bindir}/nowplaying
    install -m 0644 ${S}/nowplaying.conf ${D}${sysconfdir}/nowplaying.conf
    install -m 0755 ${S}/nowplaying.init ${D}${sysconfdir}/init.d/nowplaying

    # ST7789V3 240x240 IPS (pl-custom.dtsi panel@0): panel-mipi-dbi loads
    # "<compatible>.bin": magic "MIPI DBI", 7 zero bytes, format version 1,
    # then command, number of parameters, parameters (NOP 0x00 with one
    # parameter = delay in ms). Octal, for dash's printf:
    #   01 SWRESET, 150 ms; 11 SLPOUT, 120 ms; 3A COLMOD 55 (RGB565);
    #   36 MADCTL 00; 21 INVON (IPS); 13 NORON, 10 ms; 29 DISPON, 10 ms
    install -d ${D}${nonarch_base_libdir}/firmware
    printf 'MIPI DBI\0\0\0\0\0\0\0\001''\001\0\0\001\226''\021\0\0\001\170''\072\001\125''\066\001\0''\041\0''\023\0\0\001\012''\051\0\0\001\012' \
        > "${D}${nonarch_base_libdir}/firmware/audioone,st7789-240x240.bin"
}

FILES:${PN} += "${nonarch_base_libdir}/firmware"
CONFFILES:${PN} = "${sysconfdir}/nowplaying.conf"
RDEPENDS:${PN} = "python3-core python3-json python3-logging python3-io \
                  python3-netclient python3-threading python3-fcntl python3-shell \
                  python3-pillow"

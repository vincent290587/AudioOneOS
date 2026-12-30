FILESEXTRAPATHS:prepend := "${THISDIR}/${PN}:"

SRC_URI:append = " file://bsp.cfg"
KERNEL_FEATURES:append = " bsp.cfg"
SRC_URI += "file://user_2026-01-11-13-49-00.cfg \
            file://user_2026-09-09-18-51-00.cfg \
            "

SRC_URI += "file://0001-xlnx_spdif-clear-fifo-flush.patch \
            file://0002-xlnx_spdif-detect-rx-stream-in-prepare.patch \
            file://0003-xlnx_pl_snd_card-spdif-family-clock.patch \
            file://0004-xlnx_formatter_pcm-larger-buffers.patch \
            file://0005-ALSA-aloop-notify-lets-playback-change-params.patch \
            file://0006-xlnx_formatter_pcm-real-channel-status.patch \
            file://0007-xlnx-formatter-spdif-restart-diagnostics.patch \
            file://0008-xlnx-formatter-no-hardware-pause.patch \
            file://0009-xlnx_spdif-drain-and-flush-tx-fifo.patch \
            file://0010-xlnx_formatter_pcm-quiet-open.patch \
            file://0011-drm-tiny-audioone-hdmi.patch \
            file://0012-drm-bridge-sii902x-cec.patch \
            file://0013-drm-bridge-sii902x-ddc-by-hand.patch \
            file://0014-xlnx_formatter_pcm-announce-pre-emphasis.patch \
            "

# Audio board
SRC_URI += "file://audio-board.cfg"

# ILI9341 SPI TFT + XPT2046 touch on cape J6
SRC_URI += "file://tft.cfg"

# A/B updates (RAUC verity bundles)
SRC_URI += "file://rauc.cfg"

# USB CD drive
SRC_URI += "file://cdrom.cfg"

# HDMI: hdmi_out in the PL + SiI9022A
SRC_URI += "file://hdmi.cfg"

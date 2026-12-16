FILESEXTRAPATHS:prepend := "${THISDIR}/files:"

SRC_URI:append = " file://system-user.dtsi file://pl-custom.dtsi"

require ${@'device-tree-sdt.inc' if d.getVar('SYSTEM_DTFILE') != '' else ''}

# FPGA manager overlay: have DTG emit pl-final.dts = pl.dtsi + pl-custom.dtsi
# (deployed as pl.dtbo by plnx-deploy).
YAML_OVERLAY_CUSTOM_DTS = "pl-final.dts"
# DTG writes an empty pl-custom.dtsi next to pl-final.dts; replace it with ours
# (same as meta-xilinx-tools' dfx_dtg_common.bbclass).
do_configure:append () {
    cp ${WORKDIR}/pl-custom.dtsi ${DT_FILES_PATH}/pl-custom.dtsi
}

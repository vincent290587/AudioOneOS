# Only built because vte wants it; not in the image. Its video player needs
# gstreamer1.0-plugins-bad, whose 1.22 doesn't build against GStreamer 1.28.
PACKAGECONFIG:remove = "gstreamer"

# AirPlay receivers playing from other sources

While an AirPlay receiver plays from a phone or another app, its card on the [Home page](HOME-PAGE.md) can show
the cover, title, artist, progress and app, or that it is paused. This only shows; autostream cannot
control that music. A stereo pair cannot be started from autostream while it is busy, so its switch
stays greyed out until the music ends.

Only HomePods are read so far. An Apple TV would have to be paired first, and other makes do not
say what they play.

## Installing

It is a separate service with its own Python environment. Without it nothing changes. In the Home app,
speaker access must be **Everyone** or **Anyone On the Same Network**. From the autostream source folder:

```bash
sudo install -Dm644 -t /opt/autostream-receivers receivers/receiver_watch.py receivers/requirements.txt
sudo python3 -m venv /opt/autostream-receivers/venv
sudo /opt/autostream-receivers/venv/bin/pip install -r /opt/autostream-receivers/requirements.txt
sudo install -m644 -t /etc/systemd/system receivers/autostream_receivers.service
sudo systemctl enable --now autostream_receivers
```

It searches the network for HomePods. If it finds none, because multicast does not reach the device,
add their addresses to the end of `ExecStart` in the service file.

Nothing leaves the local network: the service reads the HomePods directly.

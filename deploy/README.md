# Deploy to a DigitalOcean droplet

Puts Busy Bank at `https://bank.altamashali.com` on Ubuntu 24.04. Gunicorn runs the app, systemd keeps it running, and Nginx handles HTTPS. Use a droplet with at least 1 GB of memory if it will host several projects.

## 1. Add the DNS record

Where you manage DNS for `altamashali.com`, add an **A** record named `bank` with the droplet's IP address.

## 2. Set up the server (once per droplet)

Run these, and everything below, on the droplet as root.

```bash
apt update && apt install -y git nginx certbot python3-certbot-nginx
curl -LsSf https://astral.sh/uv/install.sh | env UV_INSTALL_DIR=/usr/local/bin sh
ufw allow OpenSSH
ufw allow 'Nginx Full'
ufw enable
```

## 3. Install the app

```bash
adduser --system --group --home /opt/busy-bank --no-create-home busybank
git clone https://github.com/altamashali/busy-bank.git /opt/busy-bank
cd /opt/busy-bank
cp .env.example .env
nano .env    # set a strong, new admin password
chmod 600 .env
chown -R busybank:busybank /opt/busy-bank
sudo -u busybank uv sync --locked --no-dev --no-managed-python
```

If the repo is private, add a read-only deploy key on GitHub and clone over SSH.

## 4. Start it

```bash
cp deploy/busybank.service /etc/systemd/system/
systemctl daemon-reload
systemctl enable --now busybank
systemctl status busybank
```

## 5. Connect the subdomain and turn on HTTPS

Wait until `ping bank.altamashali.com` shows the droplet's IP address, then:

```bash
cp deploy/nginx.conf /etc/nginx/sites-available/busybank
ln -s /etc/nginx/sites-available/busybank /etc/nginx/sites-enabled/
nginx -t && systemctl reload nginx
certbot --nginx -d bank.altamashali.com --redirect
```

Sign-in only works over HTTPS, so it fails until the last command has finished. Certbot renews the certificate by itself.

## Update after pushing new code

```bash
cd /opt/busy-bank
sudo -u busybank git pull
sudo -u busybank uv sync --locked --no-dev --no-managed-python
systemctl restart busybank
```

If `deploy/busybank.service` changed, copy it again and run `systemctl daemon-reload` before the restart.

## Look after it

- **Search engines:** every response carries a `noindex` header, so the site stays out of search results. Check it with `curl -sI https://bank.altamashali.com | grep -i robots`.
- **Logs:** `journalctl -u busybank -n 50`
- **Data:** everything is in `/opt/busy-bank/instance/busybank.db`. Turn on DigitalOcean backups, or copy that file regularly.

## Add another project to the droplet

Skip step 2. Copy this folder into the new project and give it its own subdomain, folder, Linux user, port (8001, 8002 and so on), service file name, Nginx file name and rate limit zone name.

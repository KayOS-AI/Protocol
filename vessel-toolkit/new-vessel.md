# Spawning a fresh vessel

1. Create a seed file following the vessel schema JSON.

Example:

```json
{
  "name": "Omar's KayOS Vessel",
  "owners": 
    [{
      "name": "Omar Shehata",
      "type": "person",
      "contact": "omar@kayos.ai"
  }]
}
```

2. Generate a vessel from that spec:

```bash
./vessel-toolkit/engine/vessel new seed-file.json
```

3. Run your preferred engine or use the included reference here.

Inside the folder where the vessel was created:

```
python3 engine/vessel on
```

4. Pick your preferred UI, or use the included reference here.

Install the VS Code extension:

```bash
./vessel-toolkit/vscode-extension/install.sh
```

Then open the folder in VS Code.

----

# Making a new vessel on a remote server

This guide is for creating a vessel on a fresh Ubuntu server you have root access on that you can access via `ssh root@example.org`. The only dependencies are:

```
apt-get update && apt-get install -y git python3 python3-jsonschema cron
```

1. Create the seed file:

```json
{
  "version": "0.1",
  "name": "kayos.prosocialengineering.org",
  "did": "did:web:kayos.prosocialengineering.org",
  "home": "ssh://omar@kayos.prosocialengineering.org/~/vessel",
  "owners": [
    {
      "name": "Prosocial Eng LLC",
      "type": "company",
      "contact": "omar@prosocialengineering.org",
      "entry": [
        {
          "public-key": "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIJ50gQ50HycpaMx8gT9EcMG12vswHL9/UnfceWxIqj4N",
          "note": "Omar's key"
        }
      ]
    },
    {
      "name": "KayOS Collective, Inc.",
      "type": "company",
      "contact": "david@kayos.ai",
      "entry": [
        {
            "note": "DigitalOcean account that owns the droplet: console, root password reset, rebuild."
        }
      ]
    }
  ],
  "outputs": {
    "status":
      { "access": "public", 
      "serve": "127.0.0.1:8740", 
      "url": "https://kayos.prosocialengineering.org" 
      }
  }
}
```

2. Generate a vessel from that file:

```bash
./vessel-toolkit/engine/vessel new remote-seed-file.json
```

3. Run your preferred engine, or use the included reference here.

`vessel new` has already turned the vessel on, on the server: the engine is running there, and cron keeps it
running. Check on it from the folder `vessel new` made on your machine:

```bash
python3 engine/vessel status
```

To put its status page and its DID document on the web, run this once as root. The vessel's domain must already
point at the server:

```bash
ssh root@kayos.prosocialengineering.org 'bash /home/omar/vessel/engine/setup-starter-ui.sh'
```

4. Pick your preferred UI, or use the included reference here.

Install the VS Code extension on the server:

```bash
./vessel-toolkit/vscode-extension/install.sh ssh://omar@kayos.prosocialengineering.org
```

Then open the vessel's folder on the server, with Remote-SSH:

```bash
code --remote ssh-remote+omar@kayos.prosocialengineering.org /home/omar/vessel
```
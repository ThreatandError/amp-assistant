# AMP Assistant

A Home Assistant integration for CubeCoders AMP. It reports players, uptime, state and resource usage of the game servers managed by a local [AMP](https://cubecoders.com/AMP) panel. It can also start, stop, restart and update the servers, and send messages to their consoles.

> **Early version.** Tested with automated tests against a mock AMP server, not yet with a logged-in AMP installation. Please report problems in the issues.

This is an unofficial project, not affiliated with or endorsed by CubeCoders.

## What you get

One device per AMP instance:

| Entity | Notes |
| --- | --- |
| Players online | Player names are in the `players` attribute, which is not kept in history |
| Max players | |
| State | Running, Stopped, Starting, Updating, Failed, ... "Offline" means the AMP instance itself is stopped |
| Running | On only when the server is fully started |
| Up since | Start time; dashboards show it as "3 days ago" |
| CPU usage, Memory usage | |
| TPS | Appears the first time a server reports it |
| Start, Stop, Restart, Update server | Buttons, see below |

Plus an "AMP" device for the controller, with its own CPU, memory and start time, the total number of players and the number of servers running.

Data is refreshed every 30 seconds. New instances appear by themselves. Devices of deleted instances can be removed from their device page.

## Controlling servers

- **Start** also starts the AMP instance first if it is offline. That can take up to a minute.
- **Stop** and **Restart** act right away, without warning players. They act on the game server; its AMP instance stays on.
- **Update server** updates the game server software, the same as the Update button in AMP. It does not upgrade AMP itself.

While an AMP instance is offline, only Start is available. If AMP refuses a command, Home Assistant shows the reason.

### Console messages

Use the action **CubeCoders AMP: Send console message** (`cubecoders_amp.send_console_message`) and pick one or more servers. The text is entered as if typed in the AMP console, so on Minecraft it is a command: use `say Hello` to talk to players. Only one line can be sent at a time.

Console access is powerful (on Minecraft it can make someone an operator), so only Home Assistant administrators can use this action. Automations can use it too. The buttons are available to every Home Assistant user.

Example: warn players, then restart every night:

```yaml
triggers:
  - trigger: time
    at: "04:00:00"
actions:
  - action: cubecoders_amp.send_console_message
    data:
      device_id: YOUR_SERVER_DEVICE  # easiest to pick in the visual editor
      message: say Restarting in 5 minutes
  - delay: "00:05:00"
  - action: button.press
    target:
      entity_id: button.survival_restart
```

<!-- ha-marketplace:exclude-start -->
## Install

Requires Home Assistant 2026.8 or newer.

### With the Home Assistant Marketplace or HACS (recommended)

The Marketplace is built into Home Assistant 2026.11 and newer. On older versions, the same steps work in [HACS](https://www.hacs.xyz/).

[![Open this repository in your Home Assistant.](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=homelabber&repository=amp-assistant&category=integration)

1. Select the button above. Or, in **Settings > Marketplace**, choose **Add from link** and enter `https://github.com/homelabber/amp-assistant` with type **Integration**. Connect a GitHub account if asked: Home Assistant needs it to install this repository and check it for updates.
2. Install **CubeCoders AMP**. Restart Home Assistant if it asks you to.

If you copied the files in by hand before, do this once to start getting updates. Your settings and entities stay.

### By hand

Copies made by hand do not get updates.

1. Copy the `custom_components/cubecoders_amp` folder into the `custom_components` folder next to your `configuration.yaml` (create it if needed).
2. Restart Home Assistant.
<!-- ha-marketplace:exclude-end -->

## Updates

New versions appear under **Settings > Updates**, with their release notes. Select **Update**, then restart Home Assistant when asked. Home Assistant looks for new versions when it starts and every 48 hours after that, so an update can take up to two days to appear.

## Set up

[![Start setting up CubeCoders AMP.](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=cubecoders_amp)

1. In AMP, create a user for Home Assistant, **without two-factor authentication**. Give it only permission to view and log in to the instances you want to see. To control servers, it also needs permission to start, stop, restart and update the application and to send console input. Leave out what you do not want Home Assistant to do.
2. In Home Assistant, go to **Settings > Devices & services > Add integration > CubeCoders AMP** and enter the address of the main AMP panel, for example `http://192.168.1.10:8080`.

With `http://`, the password crosses your network unencrypted, which is another reason to use a separate, limited user. For HTTPS with a self-signed certificate, turn off "Verify SSL certificate".

## Example automation

```yaml
triggers:
  - trigger: numeric_state
    entity_id: sensor.survival_players_online
    above: 0
actions:
  - action: notify.notify
    data:
      message: "On the server: {{ state_attr('sensor.survival_players_online', 'players') | default([], true) | join(', ') }}"
```

## Troubleshooting

- **No "Up since" or player names, but the rest works:** the AMP user cannot log in to that instance. Fix its permissions, then reload the integration (otherwise it retries every 15 minutes).
- **Anything else:** download the diagnostics from the integration's page. Credentials, address and player names are removed; instance names are not.

## Tests

On Linux: `pip install pytest-homeassistant-custom-component && pytest`

## Releasing

1. Raise `version` in `custom_components/cubecoders_amp/manifest.json`.
2. Add a section with the same version to `CHANGELOG.md`.
3. Push to `main`. When all checks pass, the release is published automatically and Home Assistant offers it as an update.

## License

[MIT](LICENSE)

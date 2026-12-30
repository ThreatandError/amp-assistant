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

## Install

Requires Home Assistant 2026.8 or newer.

### With HACS

1. In HACS, open the three-dot menu, choose **Custom repositories**, and add `https://github.com/homelabber/amp-assistant` with type **Integration**.
2. Download **CubeCoders AMP** and restart Home Assistant.

### By hand

1. Copy the `custom_components/cubecoders_amp` folder into the `custom_components` folder next to your `configuration.yaml` (create it if needed).
2. Restart Home Assistant.

## Set up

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

## License

[MIT](LICENSE)

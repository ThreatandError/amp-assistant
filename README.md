# AMP Assistant

A Home Assistant integration for CubeCoders AMP. It reports players, uptime, state and resource usage of the game servers managed by a local [AMP](https://cubecoders.com/AMP) panel. It is read-only: it never starts, stops or changes anything.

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

Plus an "AMP" device for the controller, with its own CPU, memory and start time, the total number of players and the number of servers running.

Data is refreshed every 30 seconds. New instances appear by themselves. Devices of deleted instances can be removed from their device page.

## Install

Requires Home Assistant 2026.8 or newer.

### With HACS

1. In HACS, open the three-dot menu, choose **Custom repositories**, and add `https://github.com/homelabber/amp-assistant` with type **Integration**.
2. Download **CubeCoders AMP** and restart Home Assistant.

### By hand

1. Copy the `custom_components/cubecoders_amp` folder into the `custom_components` folder next to your `configuration.yaml` (create it if needed).
2. Restart Home Assistant.

## Set up

1. In AMP, create a user for Home Assistant, **without two-factor authentication**. Give it only permission to view and log in to the instances you want to see.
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

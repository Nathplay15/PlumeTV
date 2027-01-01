# Home Assistant

Install **Home Assistant** from the store of the box. It needs the
address of your server and a long-lived token (your profile → Security).
Lights, scenes, switches and shutters then answer to the remote. Locks
are shown, never opened.

"With films" runs a scene when a film starts and another one when it
ends. Channels and the gap between two episodes do not count.

## Messages and doorbell

The box also listens to Home Assistant. Home Assistant → **Messages and
doorbell on the TV** shows the address and the key:

```yaml
rest_command:
  plumetv:
    url: http://192.168.1.42:8090/api/notify
    method: POST
    content_type: application/json
    payload: >
      {"key": "THE KEY", "title": "{{ title }}", "message": "{{ message }}",
       "camera": "{{ camera | default('') }}"}

automation:
  - alias: Doorbell on the TV
    triggers:
      - trigger: state
        entity_id: binary_sensor.doorbell
        to: "on"
    actions:
      - action: rest_command.plumetv
        data: {title: Doorbell, message: Someone is at the door, camera: Entrance}
```

`camera` is the name of a camera already added in **Cameras** on the
box; an address is refused. It replaces what is on the screen: Back
returns to the home. The key only allows this, and only from the home
network.

# apps

The web apps of terrario. Each app is a folder with its own `index.html` and a symlink to the shared engine
(`engine -> ../../engine`). All apps need the engine server (port 8080): refer to [../engine/README.md](../engine/README.md).

| App | Port | Kind | Contents |
|---|---|---|---|
| [spotlines](spotlines/README.md) | 8081 | FastAPI backend + frontend | Spots for slacklines and highlines: anchors, line of sight, line physics. |
| [sterrario](sterrario/README.md) | 8082 | static page | GPX trip viewer: tracks per day, elevation profile, photos. |

## Run an app

1. Start the engine server: `cd engine && python -m mapengine.serve --port 8080`.
2. Start the app with the command in the table of the [root README](../README.md#ports).
3. Open `http://localhost:<port>`.

## Add an app

1. Make the folder and the symlink:

   ```bash
   mkdir apps/myapp && cd apps/myapp
   ln -s ../../engine engine
   ```

2. Write `index.html`. The smallest one is a copy of `engine/index.html` with the paths prefixed by `engine/` and a new `name` and
   `storagePrefix`.
3. Give the app a new port and add an IDE run configuration in `.idea/runConfigurations/`.
4. Add the app to the table above, to the root README and to `CLAUDE.md`.

Use a different `storagePrefix` for each app: the apps share `localStorage` on one host.

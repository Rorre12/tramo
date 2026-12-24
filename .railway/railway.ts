// How Tramo runs on Railway. `railway config plan` shows what would change and `railway config apply` does it.
// The keys are not here: TRAMO_DATA=/data, TELEGRAM_BOT_TOKEN, TRAMO_EDITOR_PASSWORD, INSTAGRAM_ID and INSTAGRAM_TOKEN are set with `railway variable set`.
import { defineRailway, project, service, volume } from "railway/iac";

export default defineRailway(() => {
  const region = "us-east4-eqdc4a"; // Virginia
  const data = volume("tramo-volume", { alerts: { usage: { "100": {}, "80": {}, "95": {} } }, allowOnlineResize: true, region, sizeMB: 500 });
  const tramo = service("tramo", {
    build: { buildEnvironment: "V3", builder: "DOCKERFILE", dockerfilePath: "Dockerfile" },
    healthcheck: "/api/health",
    healthcheckTimeout: 120,
    replicas: { [region]: 1 }, // only one: SQLite and the Telegram bot do not share
    volumeMounts: { "/data": data },
  });

  return project("tramo", { variables: { managed: false }, resources: [tramo, data] });
});

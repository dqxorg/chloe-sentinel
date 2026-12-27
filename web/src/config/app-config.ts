import { t } from "@/i18n";

import packageJson from "../../package.json";

const currentYear = new Date().getFullYear();

export const APP_CONFIG = {
  name: "Chloe Sentinel",
  version: packageJson.version,
  copyright: `© ${currentYear}, Chloe Sentinel.`,
  meta: {
    title: t("Chloe Sentinel — Autonomous Penetration Testing Console"),
    description: t("Console for the LLM-driven autonomous penetration testing system"),
  },
};

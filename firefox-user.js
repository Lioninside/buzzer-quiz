// Nichts darf sich ueber das Spiel legen, und es muss ohne Internet laufen.
user_pref("browser.aboutwelcome.enabled", false);
user_pref("browser.shell.checkDefaultBrowser", false);
user_pref("browser.startup.homepage_override.mstone", "ignore");
user_pref("browser.sessionstore.resume_from_crash", false);
user_pref("toolkit.startup.max_resumed_crashes", -1);
user_pref("datareporting.policy.dataSubmissionEnabled", false);
user_pref("toolkit.telemetry.reportingpolicy.firstRun", false);
user_pref("app.update.auto", false);
user_pref("network.manage-offline-status", false);
user_pref("network.captive-portal-service.enabled", false);
user_pref("full-screen-api.warning.timeout", 0);
// Ton ohne vorherigen Klick.
user_pref("media.autoplay.default", 0);
user_pref("media.autoplay.blocking_policy", 0);

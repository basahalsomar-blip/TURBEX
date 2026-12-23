# TURBEX Supabase project

Project `turbex` (ref `vgjawvphhurcsktjmkjb`, eu-central-1). Migration `turbex_people_moderation`:

- Tables `people` (device id, sha-256 of the device's secret key, name, version, first/last seen), `staff`
  (owner / honor), `bans` (until = null means forever). Row level security is on with no policies and all
  table rights are revoked from `anon`: the app cannot read or write tables directly.
- Only three functions are callable with the public key, each checks the device's secret key:
  - `checkin(p_id, p_key, p_name, p_version)` registers / updates the device, returns its state and role.
  - `mod_list(p_id, p_key)` owner / honor only: everyone with state, version and last seen.
  - `mod_act(p_id, p_key, p_action, p_target, p_minutes)` owner: ban, unban, timeout, untimeout, honor,
    unhonor. Honor: timeout / untimeout of members only.

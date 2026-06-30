from pathlib import Path
base = Path('.')
items = [
  ('sumo_config/traffic.net.xml',   base/'sumo_config'/'traffic.net.xml'),
  ('sumo_config/traffic.rou.xml',   base/'sumo_config'/'traffic.rou.xml'),
  ('sumo_config/detectors.add.xml', base/'sumo_config'/'detectors.add.xml'),
  ('build_network.py',              base/'build_network.py'),
  ('fog_simulator.py',              base/'fog_simulator.py'),
  ('logs/cloud_stats.csv',          base/'logs'/'cloud_stats.csv'),
  ('logs/fog_stats.csv',            base/'logs'/'fog_stats.csv'),
  ('logs/ml_fog_stats.csv',         base/'logs'/'ml_fog_stats.csv'),
  ('logs/fog_decisions.json',       base/'logs'/'fog_decisions.json'),
  ('logs/cloud_latencies.csv',      base/'logs'/'cloud_latencies.csv'),
  ('logs/fog_latencies.csv',        base/'logs'/'fog_latencies.csv'),
  ('logs/fog_meta.json',            base/'logs'/'fog_meta.json'),
  ('ml_model/fog_model.pkl',        base/'ml_model'/'fog_model.pkl'),
  ('analysis/output/report.json',   base/'analysis'/'output'/'report.json'),
  ('analysis/output/charts',        base/'analysis'/'output'/'waiting_over_time.png'),
  ('ifogsim/FogTrafficScenario.java', base/'ifogsim_scenario'/'src'/'org'/'fog'/'traffic'/'FogTrafficScenario.java'),
  ('ifogsim/out compiled',          base/'ifogsim_scenario'/'out'),
  ('ifogsim/results/summary',       base/'ifogsim_scenario'/'results'/'ifogsim_summary.txt'),
  ('cloud/upload_logs.py',          base/'cloud'/'upload_logs.py'),
  ('deploy_dashboard.py',           base/'deploy_dashboard.py'),
]
for k,p in items:
    ok = p.exists()
    sz = '({:,}b)'.format(p.stat().st_size) if ok and p.is_file() else '(dir)' if ok else ''
    status = 'OK     ' if ok else 'MISSING'
    print('{} {:<16} {}'.format(status, sz, k))

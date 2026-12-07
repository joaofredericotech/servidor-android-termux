const express = require('express');
const pm2 = require('pm2');
const os = require('os');
const { exec } = require('child_process');
const fs = require('fs');
const path = require('path');

const app = express();

// === CONFIGURE SEU LOGIN AQUI (via .env) ===
const AUTH_USER = process.env.DASHBOARD_AUTH_USER || 'admin';
const AUTH_PASS = process.env.DASHBOARD_AUTH_PASS || 'changeme';

// Middleware de proteção para todas as páginas e rotas da API
app.use((req, res, next) => {
  const b64auth = (req.headers.authorization || '').split(' ')[1] || '';
  const [login, password] = Buffer.from(b64auth, 'base64').toString().split(':');

  if (login && password && login === AUTH_USER && password === AUTH_PASS) {
    return next();
  }

  res.set('Basic realm="Dashboard"', 'Basic realm="LG K61 VPS Dashboard"');
  res.status(401).send('Acesso restrito. Informe usuario e senha.');
});

app.use(express.json());
app.use(express.static(path.join(__dirname, 'public')));

function getBatteryStatus() {
  return new Promise((resolve) => {
    exec('termux-battery-status', { timeout: 2000 }, (err, stdout) => {
      if (err) return resolve(null);
      try { resolve(JSON.parse(stdout)); } catch { resolve(null); }
    });
  });
}

app.get('/api/status', async (req, res) => {
  const battery = await getBatteryStatus();
  pm2.connect((err) => {
    if (err) return res.status(500).json({ error: err.message });
    pm2.list((err, list) => {
      pm2.disconnect();
      if (err) return res.status(500).json({ error: err.message });
      const processos = list.map((p) => ({
        id: p.pm_id,
        nome: p.name,
        status: p.pm2_env.status,
        cpu: p.monit ? p.monit.cpu : 0,
        ram_mb: p.monit ? Math.round(p.monit.memory / 1024 / 1024) : 0,
        uptime: p.pm2_env.pm_uptime,
        restarts: p.pm2_env.restart_time,
      }));
      res.json({
        sistema: {
          ram_total_mb: Math.round(os.totalmem() / 1024 / 1024),
          ram_livre_mb: Math.round(os.freemem() / 1024 / 1024),
          uptime_segundos: os.uptime(),
        },
        bateria: battery,
        processos,
      });
    });
  });
});

app.post('/api/action/:acao/:nome', (req, res) => {
  const { acao, nome } = req.params;
  if (!['restart', 'stop', 'start'].includes(acao)) return res.status(400).json({ error: 'Ação inválida' });
  pm2.connect((err) => {
    if (err) return res.status(500).json({ error: err.message });
    pm2[acao](nome, (err) => {
      pm2.disconnect();
      if (err) return res.status(500).json({ error: err.message });
      res.json({ ok: true });
    });
  });
});

app.get('/api/logs/:nome', (req, res) => {
  const { nome } = req.params;
  pm2.connect((err) => {
    if (err) return res.status(500).json({ error: err.message });
    pm2.describe(nome, (err, desc) => {
      pm2.disconnect();
      if (err || !desc || !desc[0]) return res.status(404).json({ error: 'Processo não encontrado' });
      const ler = (arq) => {
        try { return fs.existsSync(arq) ? fs.readFileSync(arq, 'utf8').split('\n').slice(-40).join('\n') : 'Sem logs.'; }
        catch { return 'Erro ao ler log.'; }
      };
      res.json({ out: ler(desc[0].pm2_env.pm_out_log_path), err: ler(desc[0].pm2_env.pm_err_log_path) });
    });
  });
});

app.listen(3001, '0.0.0.0', () => console.log('Dashboard protegido online na porta 3001'));

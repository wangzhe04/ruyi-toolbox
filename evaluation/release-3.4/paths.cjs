// Where things lie on this computer. Set these before running anything here; see README.md.
const path = require('node:path'), os = require('node:os');
const at = (name, usual = '') => (process.env[name] || usual).replace(/\\/g, '/').replace(/\/$/, '');
const SRC = at('RUYI_SRC', path.resolve(__dirname, '../..')), EVAL = at('RUYI_EVAL', path.join(os.homedir(), 'ruyi-eval')) + '/';
module.exports = { SRC, EVAL, WORKBENCH: at('RUYI_WORKBENCH'), MODELS: at('RUYI_MODELS', EVAL + 'models') + '/', PYTHON: at('RUYI_PYTHON', 'python') };

/** 文件功能：运行飞牛打包、安装、升级与发布检查脚本，验证桌面网关、浏览器源站和 Release 重试行为。 */
import { execFileSync, spawnSync } from 'node:child_process'
import fs from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import { afterEach, beforeEach, describe, expect, it } from 'vitest'
import { parse } from 'yaml'

// Windows 默认的 bash.exe 可能指向 WSL，使用当前 Git 安装自带的 Bash。
const windows = process.platform === 'win32'
const bash = windows
  ? path.resolve(execFileSync('git', ['--exec-path'], { encoding: 'utf8' }).trim(), '../../../bin/bash.exe')
  : 'bash'
const cmd = 'deploy/fnos/web-presentation/cmd'
const config = 'web-presentation.env'
let dir: string
let sandbox: string
let share: string

beforeEach(() => {
  sandbox = fs.mkdtempSync(path.join(os.tmpdir(), 'wp-fnos-'))
  dir = path.join(sandbox, '@appdata', 'com.llmxpm.web-presentation')
  share = path.join(sandbox, '@appshare', 'web-presentation')
  for (const part of [dir, path.join(share, 'objects'), path.join(share, 'backups')]) {
    fs.mkdirSync(part, { recursive: true })
  }
})

afterEach(() => {
  fs.rmSync(sandbox, { recursive: true, force: true })
})

/** 仅在独立目录中执行测试脚本，保留错误输出以便定位失败原因。 */
function run(script: string, env: Record<string, string>) {
  const result = spawnSync(bash, ['-eo', 'pipefail', '-c', script], {
    cwd: dir, encoding: 'utf8', env: { ...process.env, ...env }, timeout: 10000,
  })
  if (result.error) throw result.error
  return result
}

/** 使用向导参数调用真实生命周期入口，应用数据落在当前测试目录。 */
function lifecycle(script: string, business: string, preview: string, port = '18080', extra: Record<string, string> = {}) {
  return run(`export PATH="$PWD:$PATH"; bash cmd/${script}`, {
    TRIM_PKGVAR: '.', TRIM_TEMP_LOGFILE: './error.log', TRIM_SERVICE_PORT: port,
    wizard_access_mode: business.startsWith('https:') ? 'proxy' : 'lan',
    wizard_business_host: business, wizard_preview_host: preview, wizard_port: port,
    wizard_admin_password: 'temporary-test-only', wizard_timezone: 'UTC',
    TRIM_DATA_SHARE_PATHS: '../../@appshare/web-presentation/objects:../../@appshare/web-presentation/backups',
    ...extra,
  })
}

describe('飞牛浏览器地址', () => {
  beforeEach(() => {
    // 隔离宿主 Docker，模拟停止状态、查询失败及只读验仓结果。
    fs.writeFileSync(path.join(dir, 'docker'), `#!/bin/bash
case "$1" in
  ps) [[ $TEST_STATE != denied ]] || exit 1; echo "$TEST_STATE" ;;
  run)
    if [[ $2 == --rm && $3 == -i ]]; then
      [[ $TEST_COPY != fail && "$*" == *"/old-data,readonly"* && "$*" == *"/old-vault,readonly"* ]] || exit 1
      stage=.wp-upgrade-053
      read -r instance repo < "$stage/ledger/current"
      printf '%s' "$instance" > "$stage/new/.wp-instance"
      cp data/web_presentation.db "$stage/new/"
    else
      [[ $TEST_STATE != badkey ]] || exit 1
      echo independent
    fi ;;
  *) exit 1 ;;
esac
`, { mode: 0o755 })
    fs.cpSync(cmd, path.join(dir, 'cmd'), { recursive: true })
    fs.copyFileSync('deploy/fnos/web-presentation/app/docker/read-config.sh', path.join(dir, 'read-config.sh'))
    if (windows) {
      // Git Bash 缺少 Linux 的时区数据库，仅替换测试副本中的时区目录。
      const source = path.join(dir, 'cmd/install_parameters')
      fs.writeFileSync(source, fs.readFileSync(source, 'utf8').replace('/usr/share/zoneinfo/', './'))
      fs.writeFileSync(path.join(dir, 'UTC'), '')
    }
  })

  it('新安装不能隐式启用同地址预览', () => {
    expect(lifecycle('install_init', 'nas', '').status).toBe(1)
    const wizard = JSON.parse(fs.readFileSync('deploy/fnos/web-presentation/wizard/install', 'utf8'))
    const [, , mode, preview] = wizard[0].items
    expect(mode).toMatchObject({ type: 'radio', initValue: 'isolated' })
    expect(mode.options.map((option: { value: string }) => option.value)).toEqual(['isolated', 'same'])
    expect(mode.helpText).toContain('登录权限')
    expect(preview.rules?.some((rule: { required?: boolean }) => rule.required)).not.toBe(true)
    expect(preview.initValue).toBeUndefined()
  })

  it('共享目录与 Compose 安装卷不一致时不初始化，省略共享路径时沿用私有卷', () => {
    const wrong = lifecycle('install_callback', 'nas', 'preview', '18080', { TRIM_APPDEST_VOL: '../other' })
    expect(wrong.status).toBe(1)
    expect(wrong.stderr).toContain('与安装卷不一致')
    expect(fs.existsSync(path.join(dir, '.wp-layout'))).toBe(false)
    const result = lifecycle('install_callback', 'nas', 'preview', '18080', { TRIM_DATA_SHARE_PATHS: '' })
    expect(result.status, result.stderr).toBe(0)
    const [instance, repo] = fs.readFileSync(path.join(dir, '.wp-layout/current'), 'utf8').trim().split(' ')
    expect(fs.readFileSync(path.join(share, 'objects', instance, '.wp-ready'), 'utf8')).toBe(instance)
    expect(fs.readFileSync(path.join(share, 'backups', repo, '.wp-repository'), 'utf8')).toBe(repo)
  })

  it('更换挂载时复用原登记仓库，拒绝同编号的替代目录', () => {
    expect(lifecycle('install_callback', 'nas', 'preview').status).toBe(0)
    const [, repo] = fs.readFileSync(path.join(dir, '.wp-layout/current'), 'utf8').trim().split(' ')
    const folder = path.join(share, 'backups', repo)
    fs.writeFileSync(path.join(folder, 'identity'), 'original')
    const upgrade = () => lifecycle('upgrade_init', '', '', '18080', { TRIM_APPDEST_VOL: '../..' })
    expect(upgrade().status).toBe(0)
    fs.renameSync(folder, folder + '-original')
    fs.mkdirSync(folder)
    fs.writeFileSync(path.join(folder, '.wp-repository'), repo)
    expect(upgrade().status).toBe(1)
    expect(fs.readFileSync(path.join(folder + '-original', 'identity'), 'utf8')).toBe('original')
  }, 15000)

  it('先配置访问和服务，最后由管理员主动选择是否接管备份', () => {
    const wizard = JSON.parse(fs.readFileSync('deploy/fnos/web-presentation/wizard/install', 'utf8'))
    const steps = wizard.map(({ items }: { items: { field?: string }[] }) =>
      items.map(item => item.field).filter(Boolean))
    expect(steps).toEqual([
      ['wizard_access_mode', 'wizard_business_host', 'wizard_preview_mode', 'wizard_preview_host'],
      ['wizard_admin_password', 'wizard_port', 'wizard_timezone'],
      ['wizard_takeover', 'wizard_repository'],
    ])
    const [takeover, repository] = wizard[2].items
    expect(takeover.initValue).toBe('no')
    expect(repository.rules?.some((rule: { required?: boolean }) => rule.required)).not.toBe(true)
    expect(JSON.parse(fs.readFileSync('deploy/fnos/web-presentation/wizard/upgrade', 'utf8'))[0].items[0].helpText)
      .toContain('v0.5.3')
  })

  it.each(['upgrade_init', 'upgrade_callback', 'install_callback'])(
    '未确认来源版本时 %s 拒绝接入旧数据',
    (script) => {
      const originals = {
        [config]: 'WP_FNOS_SERVICE_PORT=18080\n',
        'data/web_presentation.db': 'database',
        'data/assets/1/file.png': 'asset',
        'data/backup.key': 'recovery-key',
        'backups/identity': 'repository',
      }
      for (const [name, content] of Object.entries(originals)) {
        fs.mkdirSync(path.dirname(path.join(dir, name)), { recursive: true })
        fs.writeFileSync(path.join(dir, name), content)
      }
      const result = lifecycle(script, 'nas', 'preview', '18080', { TRIM_DATA_SHARE_PATHS: './missing/objects' })
      expect(result.status).toBe(1)
      expect(fs.readFileSync(path.join(dir, 'error.log'), 'utf8')).toContain('v0.5.3')
      for (const [name, content] of Object.entries(originals)) {
        expect(fs.readFileSync(path.join(dir, name), 'utf8')).toBe(content)
      }
      expect(fs.existsSync(path.join(dir, '.wp-layout'))).toBe(false)
      expect(fs.existsSync(path.join(dir, 'data/.fnos-admin-password'))).toBe(false)
    },
  )

  it('0.5.3 先检查配置，停机复制成功才发布；重试沿用同一实例及原件', () => {
    fs.mkdirSync(path.join(dir, 'data'))
    fs.mkdirSync(path.join(dir, 'backups'))
    fs.mkdirSync(path.join(dir, 'docker-app/docker'), { recursive: true })
    fs.writeFileSync(path.join(dir, 'docker-app/docker/upgrade_053.py'), '# test')
    fs.writeFileSync(path.join(dir, config), 'WP_FNOS_SERVICE_PORT=18080\n')
    fs.writeFileSync(path.join(dir, 'data/web_presentation.db'), 'old-database')
    fs.writeFileSync(path.join(dir, 'backups/identity'), 'old-repo')
    const upgrade = (script: string, extra = {}) => lifecycle(script, 'nas', 'preview', '18080', {
      TRIM_OLD_APPVER: '0.5.3', TRIM_APPDEST: './docker-app', ...extra,
    })
    expect(upgrade('upgrade_init', { TRIM_DATA_SHARE_PATHS: './not-ready' }).status).toBe(0)
    expect(upgrade('upgrade_callback', { TEST_STATE: 'running' }).status).toBe(1)
    expect(fs.existsSync(path.join(dir, '.wp-upgrade-053'))).toBe(false)
    expect(upgrade('upgrade_callback', { TEST_COPY: 'fail' }).status).toBe(1)
    expect(fs.existsSync(path.join(dir, '.wp-layout/current'))).toBe(false)
    expect(fs.readFileSync(path.join(dir, 'data/web_presentation.db'), 'utf8')).toBe('old-database')
    const expected = fs.readFileSync(path.join(dir, '.wp-upgrade-053/ledger/current'), 'utf8')
    // 模拟仓库已经改名、旧数据尚未移动时中断，重试不得重做复制或创建新实例。
    fs.writeFileSync(path.join(dir, 'mv'), `#!/bin/bash
if [[ $* == *"/.wp-legacy-053/data" ]]; then exit 1; fi
exec /usr/bin/mv "$@"
`, { mode: 0o755 })
    expect(upgrade('upgrade_callback').status).toBe(1)
    expect(fs.existsSync(path.join(dir, '.wp-layout/current'))).toBe(false)
    expect(fs.readFileSync(path.join(dir, '.wp-upgrade-053/new/.wp-legacy-053/backups/identity'), 'utf8')).toBe('old-repo')
    fs.unlinkSync(path.join(dir, 'mv'))
    for (let i = 0; i < 2; i++) {
      const result = upgrade('upgrade_callback', { TEST_COPY: 'fail' })
      expect(result.status, result.stderr).toBe(0)
      expect(fs.readFileSync(path.join(dir, '.wp-layout/current'), 'utf8')).toBe(expected)
      const original = path.join(dir, 'data/.wp-legacy-053')
      expect(fs.readFileSync(path.join(original, 'data/web_presentation.db'), 'utf8')).toBe('old-database')
      expect(fs.readFileSync(path.join(original, 'backups/identity'), 'utf8')).toBe('old-repo')
      expect(fs.existsSync(path.join(dir, 'data/.fnos-admin-password'))).toBe(false)
    }
  }, 30000)

  it('拒绝覆盖未登记的旧数据', () => {
    fs.mkdirSync(path.join(dir, 'data'))
    fs.writeFileSync(path.join(dir, 'data/web_presentation.db'), 'legacy')
    expect(lifecycle('install_callback', 'nas', 'preview').status).toBe(1)
    expect(fs.existsSync(path.join(dir, 'data'))).toBe(true)
  })

  it.each(['yes', 'no'])('保留、重置、重装接管 %s 和彻底卸载只处理登记目录', (takeover) => {
    const install = () => lifecycle('install_callback', 'nas', 'preview', '18080', { wizard_takeover: takeover })
    const uninstall = (wizard_removal = 'keep', wizard_confirm_removal = '') =>
      lifecycle('uninstall_init', 'nas', 'preview', '18080', { wizard_removal, wizard_confirm_removal })
    const current = () => fs.readFileSync(path.join(dir, '.wp-layout/current'), 'utf8').trim().split(' ')
    expect(lifecycle('install_callback', 'nas', 'preview').status).toBe(0)
    const [instance, repo] = current()
    const key = path.join(dir, 'data/backup.key')
    const identity = path.join(share, 'backups', repo, 'identity')
    fs.writeFileSync(identity, 'vault')
    fs.writeFileSync(key, 'secret')
    fs.writeFileSync(path.join(share, 'objects/other'), 'untouched')
    expect(uninstall().status).toBe(0)
    expect(install().status).toBe(0)
    expect(current()).toEqual([instance, repo])
    expect(uninstall('reset').status).toBe(1)
    expect(uninstall('reset', '重置').status).toBe(0)
    expect(fs.existsSync(path.join(dir, 'data'))).toBe(false)
    expect(install().status).toBe(0)
    const [fresh, selected] = current()
    expect(fresh).not.toBe(instance)
    expect(selected).toBe(takeover === 'yes' ? repo : fresh)
    expect(fs.existsSync(key)).toBe(takeover === 'yes')
    expect(fs.existsSync(path.join(dir, 'data/.wp-takeover'))).toBe(takeover === 'yes')
    expect(uninstall('purge', '重置').status).toBe(1)
    expect(fs.readFileSync(identity, 'utf8')).toBe('vault')
    expect(fs.existsSync(path.join(share, 'objects', instance))).toBe(true)
    const purge = uninstall('purge', '彻底卸载')
    expect(purge.status, purge.stderr).toBe(0)
    expect(fs.existsSync(path.join(dir, '.wp-layout'))).toBe(false)
    expect(fs.readdirSync(path.join(share, 'objects'))).toEqual(['other'])
    expect(fs.readdirSync(path.join(share, 'backups'))).toEqual([])
  }, 30000)

  it('停机、密钥或目录归属检查失败时不删除任何数据', () => {
    expect(lifecycle('install_callback', 'nas', 'preview').status).toBe(0)
    const [id] = fs.readFileSync(path.join(dir, '.wp-layout/current'), 'utf8').split(' ')
    const key = path.join(dir, 'data/backup.key')
    const root = path.join(share, 'objects', id)
    const identity = path.join(share, 'backups', id, 'identity')
    fs.writeFileSync(identity, 'vault')
    const remove = (TEST_STATE = '') => lifecycle('uninstall_init', 'nas', 'preview', '18080', {
      wizard_removal: 'reset', wizard_confirm_removal: '重置', TEST_STATE,
    })
    expect(remove().status).toBe(1)
    fs.writeFileSync(key, 'secret')
    for (const state of ['running', 'denied', 'badkey']) expect(remove(state).status).toBe(1)
    fs.renameSync(root, root + '-original')
    fs.mkdirSync(root)
    fs.writeFileSync(path.join(root, '.wp-ready'), id)
    expect(lifecycle('uninstall_init', 'nas', 'preview', '18080', {
      wizard_removal: 'purge', wizard_confirm_removal: '彻底卸载',
    }).status).toBe(1)
    expect(fs.readFileSync(identity, 'utf8')).toBe('vault')
    expect(fs.readFileSync(key, 'utf8')).toBe('secret')
    expect(fs.existsSync(root)).toBe(true)
  }, 30000)

  it('拒绝接管后再次重置可选旧仓库，接管中断后仍可重试', () => {
    const install = (wizard_takeover = 'no') => lifecycle('install_callback', 'nas', 'preview', '18080', { wizard_takeover })
    const reset = () => lifecycle('uninstall_init', 'nas', 'preview', '18080', {
      wizard_removal: 'reset', wizard_confirm_removal: '重置',
    })
    expect(install().status).toBe(0)
    const [id] = fs.readFileSync(path.join(dir, '.wp-layout/current'), 'utf8').split(' ')
    const key = path.join(dir, 'data/backup.key')
    fs.writeFileSync(path.join(share, 'backups', id, 'identity'), 'vault')
    fs.writeFileSync(key, 'secret')
    expect(reset().status).toBe(0)
    expect(install().status).toBe(0)
    expect(reset().status).toBe(0)
    const fail = path.join(dir, 'cp')
    fs.writeFileSync(fail, '#!/bin/bash\nexit 1\n', { mode: 0o755 })
    expect(install('yes').status).not.toBe(0)
    expect(fs.readFileSync(path.join(dir, '.wp-layout/key-' + id), 'utf8')).toBe('secret')
    expect(install().status).toBe(1)
    fs.unlinkSync(fail)
    expect(install('yes').status).toBe(0)
    expect(fs.readFileSync(key, 'utf8')).toBe('secret')
    fs.writeFileSync(path.join(dir, 'data/.wp-ever-active'), '1')
    expect(install().status).toBe(1)
  }, 45000)

  it('切换过数据版本的实例重装时不保留临时密码', () => {
    expect(lifecycle('install_callback', 'nas', 'preview').status).toBe(0)
    const password = path.join(dir, 'data/.fnos-admin-password')
    expect(fs.existsSync(password)).toBe(true)
    fs.writeFileSync(path.join(dir, 'data/.wp-active.json'), '{}')
    expect(lifecycle('install_callback', 'nas', 'preview').status).toBe(0)
    expect(fs.existsSync(password)).toBe(false)
  })

  it('拒绝执行持久化配置中的命令并拒绝非法跳转地址', () => {
    expect(lifecycle('install_callback', 'nas', 'preview').status).toBe(0)
    const file = path.join(dir, config)
    const original = fs.readFileSync(file, 'utf8')
    for (const value of [original + 'EXTRA=$(touch marker)\n', original.replaceAll('nas:', 'nas";#:')]) {
      fs.writeFileSync(file, value)
      expect(run('. ./read-config.sh; read_fnos_config web-presentation.env', {}).status).toBe(1)
      expect(fs.existsSync(path.join(dir, 'marker'))).toBe(false)
    }
  })

  it.each([
    ['192.168.1.20', '', '80', 'http://192.168.1.20', 'http://192.168.1.20'],
    ['NAS', 'Preview.home.arpa', '80', 'http://nas', 'http://preview.home.arpa'],
    ['nas', '', '18080', 'http://nas:18080', 'http://nas:18080'],
    ['https://WP.example.com:443/', '', '18080', 'https://wp.example.com', 'https://wp.example.com'],
    ['https://wp.example.com:8443', '', '19080', 'https://wp.example.com:8443', 'https://wp.example.com:8443'],
    ['https://nas:443', 'https://preview:8443', '80', 'https://nas', 'https://preview:8443'],
  ])('安装 %s 和 %s，服务端口 %s', (business, preview, port, workbench, runtime) => {
    const mode = { wizard_preview_mode: preview ? 'isolated' : 'same' }
    for (const stage of ['install_init', 'install_callback']) {
      const result = lifecycle(stage, business, preview, port, mode)
      expect(result.status, result.stderr).toBe(0)
    }
    expect(fs.readdirSync(path.join(share, 'backups'))).toHaveLength(1)
    const loaded = run('. ./read-config.sh; read_fnos_config web-presentation.env; echo "$CORS_ORIGINS"', {})
    expect(loaded.status, loaded.stderr).toBe(0)
    expect(loaded.stdout.trim()).toBe(JSON.stringify([workbench]))
    const lines = fs.readFileSync(path.join(dir, config), 'utf8').split('\n')
    expect(lines).toEqual(expect.arrayContaining([
      `BACKEND_PUBLIC_BASE_URL=${workbench}`,
      `CORS_ORIGINS='${JSON.stringify([new URL(workbench).origin])}'`,
      `RUNTIME_PUBLIC_BASE_URL=${runtime}/runtime`,
      `PREVIEW_ORIGIN_ISOLATION_ENABLED=${workbench !== runtime}`,
      `SESSION_SECURE=${workbench.startsWith('https:')}`,
      `WP_FNOS_SERVICE_PORT=${port}`,
    ]))
  }, 15000)

  it.each([
    ['nas', 'NAS', 'isolated', '与工作台共用地址'],
    ['nas', '同地址', 'isolated', '留空'],
    ['https://wp.example.com', '', 'isolated', '与工作台共用地址'],
    ['https://wp.example.com', 'https://WP.example.com:8443/', 'isolated', '相同的主机名'],
    ['https://wp.example.com', 'https://preview.example.com', 'same', '留空'],
    ['https://wp.example.com/runtime', '', 'same', 'HTTPS 根地址'],
    ['nas', '', 'unknown', '预览方式'],
  ])('拒绝矛盾的预览选项 %s %s %s 并提示修正方式', (business, preview, mode, hint) => {
    const result = lifecycle('install_callback', business, preview, '18080', { wizard_preview_mode: mode })
    expect(result.status).toBe(1)
    expect(fs.readFileSync(path.join(dir, 'error.log'), 'utf8')).toContain(hint)
    expect(fs.existsSync(path.join(dir, config))).toBe(false)
    expect(fs.existsSync(path.join(dir, '.wp-layout'))).toBe(false)
  })

  it('升级保留单域名 HTTPS，启动拒绝不一致的地址、隔离和会话策略', () => {
    expect(lifecycle('install_callback', 'https://wp.example.com', '', '18080', { wizard_preview_mode: 'same' }).status).toBe(0)
    const file = path.join(dir, config)
    const original = fs.readFileSync(file, 'utf8')
    for (const stage of ['upgrade_init', 'upgrade_callback']) {
      expect(lifecycle(stage, '', '').status).toBe(0)
      expect(fs.readFileSync(file, 'utf8')).toBe(original)
    }
    for (const invalid of [
      original.replace('SESSION_SECURE=true', 'SESSION_SECURE=false'),
      original.replace('wp.example.com/runtime', 'wp.example.com:8443/runtime'),
      original.replace('ISOLATION_ENABLED=false', 'ISOLATION_ENABLED=true')
        .replace('wp.example.com/runtime', 'WP.example.com:8443/runtime'),
      original.replace('ISOLATION_ENABLED=false', 'ISOLATION_ENABLED=true')
        .replace('https://wp.example.com/runtime', 'http://preview.example.com/runtime'),
    ]) {
      fs.writeFileSync(file, invalid)
      expect(run('. ./read-config.sh; read_fnos_config web-presentation.env', {}).status).toBe(1)
    }
  }, 20000)

  it.each([
    ['192.168.1.20', '0xC0A80114'],
    ['192.168.1.20', '192.168.1.0x14'],
    ['192.168.1.20', '0300.0250.1.024'],
    ['0xc0a80114', 'preview'],
    ['https://192.168.1.20', 'https://0xc0a80114'],
    ['https://nas:443', 'https://NAS:8443'],
  ])('拒绝不规范或同主机的隔离地址 %s 和 %s', (business, preview) => {
    const result = lifecycle('install_init', business, preview)
    expect(result.status).toBe(1)
    expect(result.stderr).toMatch(/主机名|根地址|IPv4/)
  })

  it('升级时同步修正旧 HTTP 地址与 CORS，重复执行不改变结果', () => {
    const file = path.join(dir, config)
    expect(lifecycle('install_callback', 'nas', 'preview', '80').status).toBe(0)
    const old = 'BACKEND_PUBLIC_BASE_URL=http://nas:80\nRUNTIME_PUBLIC_BASE_URL=http://preview:80/runtime\n'
      + 'CORS_ORIGINS=\'["http://nas:80"]\'\nWP_FNOS_SERVICE_PORT=80\n'
    fs.writeFileSync(file, old)
    expect(lifecycle('upgrade_init', 'nas', 'preview', '80').status).toBe(0)
    for (let attempt = 0; attempt < 2; attempt++) {
      expect(lifecycle('upgrade_callback', 'nas', 'preview', '80').status).toBe(0)
      expect(fs.readdirSync(path.join(share, 'backups'))).toHaveLength(1)
      expect(fs.readFileSync(file, 'utf8')).toBe(old.replaceAll(':80', ''))
    }
  })

  it('升级前拒绝旧配置中的非标准 IPv4，不改原配置', () => {
    expect(lifecycle('install_callback', 'nas', 'preview', '80').status).toBe(0)
    const old = 'BACKEND_PUBLIC_BASE_URL=http://192.168.1.20:18080\nRUNTIME_PUBLIC_BASE_URL=http://0xc0a80114:18080/runtime\n'
    fs.writeFileSync(path.join(dir, config), old)
    const result = lifecycle('upgrade_init', 'nas', 'preview')
    expect(result.status).toBe(1)
    expect(result.stderr).toContain('RUNTIME_PUBLIC_BASE_URL')
    expect(fs.readFileSync(path.join(dir, config), 'utf8')).toBe(old)
  })

  it('回源端口为 80 时，升级保留 HTTPS 自定义端口', () => {
    const business = 'https://nas:80'
    const preview = 'https://preview:8080'
    expect(lifecycle('install_callback', business, preview, '80').status).toBe(0)
    const file = path.join(dir, config)
    const original = fs.readFileSync(file, 'utf8')
    expect(original).toContain(`BACKEND_PUBLIC_BASE_URL=${business}\n`)
    expect(lifecycle('upgrade_callback', business, preview, '80').status).toBe(0)
    expect(fs.readFileSync(file, 'utf8')).toBe(original)
  })
})

// CI 与发布环境都提供 jq。本地缺少该命令时仍可单独验证安装和升级。
const hasJq = spawnSync('jq', ['--version']).status === 0
describe.skipIf(!process.env.CI && !hasJq)('飞牛 Release 附件', () => {
  const workflow = parse(fs.readFileSync('.github/workflows/platform-release.yml', 'utf8'))
  const steps = workflow.jobs['publish-fnos-package'].steps
  const check = steps.find((step: { id?: string }) => step.id === 'asset').run
  const name = 'web-presentation-v1.2.3.fpk'

  it.each([
    { title: '仅有其他附件时继续打包', assets: [{ name: 'other.fpk', state: 'uploaded', size: 42 }], status: 0, needed: true },
    { title: '已上传非空附件时跳过', assets: [{ name, state: 'uploaded', size: 42 }], status: 0, needed: false },
    { title: '拒绝未完成的上传', assets: [{ name, state: 'starter', size: 42 }], status: 1, needed: false },
    { title: '拒绝已上传的空文件', assets: [{ name, state: 'uploaded', size: 0 }], status: 1, needed: false },
    { title: '拒绝缺少大小的附件', assets: [{ name, state: 'uploaded' }], status: 1, needed: false },
  ])('$title', ({ assets, status, needed }) => {
    // 仅模拟 gh 返回的 JSON，直接执行工作流里的判断和输出逻辑。
    const script = [
      'gh() { printf "%s\\n" "$RELEASE_JSON"; }',
      windows ? 'jq() { command jq -b "$@"; }' : '',
      check,
    ].join('\n')
    const output = path.join(dir, 'output')
    fs.writeFileSync(output, '')
    const result = run(script, {
      RELEASE_TAG: 'v1.2.3', RELEASE_JSON: JSON.stringify({ assets }),
      GITHUB_OUTPUT: 'output', GITHUB_REPOSITORY: 'test/test',
    })
    expect(result.status, result.stderr).toBe(status)
    if (status !== 0) expect(result.stdout).toContain('::error::')
    expect(fs.readFileSync(output, 'utf8').trim()).toBe(needed ? 'needed=true' : '')
  })
})

describe('飞牛桌面入口与 Compose', () => {
  it('仅在私有仓库向 Release 附加签名包', () => {
    const workflow = parse(fs.readFileSync('.github/workflows/platform-release.yml', 'utf8'))
    expect(workflow.jobs['publish-fnos-package'].if).toMatch(/^github.event.repository.private && /)
  })

  it('打包时仅对网关路径换掉点号，桌面 ID 和 Socket 挂载保留登记包名', () => {
    // 只替代 fnpack 归档，保留真实打包脚本完成变量替换后的目录。
    fs.cpSync('deploy/fnos/web-presentation', path.join(dir, 'web-presentation'), { recursive: true })
    fs.copyFileSync('deploy/fnos/build-fpk.sh', path.join(dir, 'build-fpk.sh'))
    const appName = 'com.llmxpm.web-presentation'
    const result = run([
      'export staged="$PWD/staged"',
      'fnpack() { cp -R -- "$3" "$staged" && touch "$APP_NAME.fpk"; }',
      'export -f fnpack',
      `bash build-fpk.sh v1.2.3 sha256:${'a'.repeat(64)} dist --nosign`,
    ].join('\n'), { APP_NAME: appName })
    expect(result.status, result.stderr).toBe(0)

    const read = (file: string) => fs.readFileSync(path.join(dir, 'staged', file), 'utf8')
    const manifest = read('manifest').split(/\r?\n/)
    expect(manifest).toContain(`appname=${appName}`)
    expect(manifest).toContain('disable_authorization_path=true')
    expect(manifest.some(line => /^changelog=.+/.test(line))).toBe(true)
    expect(manifest).toContain(`desktop_applaunchname=${appName}.main`)
    const entry = JSON.parse(read('app/ui/config'))['.url'][`${appName}.main`]
    const prefix = '/app/com-llmxpm-web-presentation'
    expect(entry).toMatchObject({
      gatewayPrefix: prefix, url: prefix, gatewaySocket: 'workbench.sock', type: 'url', allUsers: false,
    })

    const service = parse(read('app/docker/docker-compose.yaml')).services['platform-lite']
    expect(read('cmd/storage_checks')).toContain(`image='${service.image}'`)
    expect(service.image).toContain(`v1.2.3@sha256:${'a'.repeat(64)}`)
    expect(service.ports).toEqual(['0.0.0.0:${TRIM_SERVICE_PORT:-18080}:80'])
    expect(service.environment).toMatchObject({ BACKEND_HOST: '127.0.0.1', RUNTIME_SERVER_HOST: '127.0.0.1' })
    expect(service.logging.options).toEqual({ 'max-size': '10m', 'max-file': '3' })
    expect(service.volumes).toContain('${TRIM_APPDEST:-/var/apps/' + appName + '/target}:/fnos-entry')
    const socket = `/fnos-entry/${entry.gatewaySocket}`
    expect(read('app/docker/start-fnos.sh')).toContain(`socket=${socket}`)
    expect(read('app/docker/fnos-privacy.html')).toContain('用户协议与隐私政策')
    for (const wizard of ['install', 'upgrade']) {
      expect(JSON.stringify(JSON.parse(read('wizard/' + wizard)))).toContain('/fnos-privacy.html')
    }
    expect(service.healthcheck.test[1]).toContain(`--unix-socket ${socket}`)
    expect(service.healthcheck.test[1]).toContain(`http://localhost${entry.url}`)
  })

  it('复用 Docker 内置 bridge，不新建自定义网络', () => {
    const config = parse(
      fs.readFileSync('deploy/fnos/web-presentation/app/docker/docker-compose.yaml', 'utf8'),
    )
    expect(config.networks).toBeUndefined()
    expect(config.services['platform-lite'].network_mode).toBe('bridge')
    expect(config.services['platform-lite'].networks).toBeUndefined()
  })
})

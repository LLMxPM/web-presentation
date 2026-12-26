/** 文件功能：确保官方部署模板为 Backend 提供独立备份卷，旧数据卷保持原位。 */
import { readFileSync } from 'node:fs'
import { expect, it } from 'vitest'
import { parse } from 'yaml'

it.each([
  ['deploy/compose/compose.sqlite-lite.yml', 'platform-lite', 'lite'],
  ['deploy/compose/compose.prod.yml', 'backend', 'backend'],
  ['deploy/compose/compose.runtime-roles.yml', 'backend', 'backend'],
  ['deploy/fnos/web-presentation/app/docker/docker-compose.yaml', 'platform-lite', 'fnos'],
])('%s 仅业务服务挂载独立备份目录', (file, backend, prefix) => {
  const config = parse(readFileSync(file, 'utf8'), { merge: true })
  const volumes: string[] = config.services[backend].volumes
  const base = prefix === 'fnos' ? '${TRIM_PKGVAR:-/var/apps/@APP_NAME@/var}/' : prefix + '-'
  expect(volumes).toContain(base + 'data:/app/backend/data')
  if (prefix === 'fnos') {
    const resource = JSON.parse(readFileSync('deploy/fnos/web-presentation/config/resource', 'utf8'))
    for (const name of ['objects', 'backups']) {
      expect(resource['data-share'].shares).toContainEqual({ name: 'web-presentation/' + name })
      expect(volumes).toContain('/var/apps/@APP_NAME@/share/' + name + ':/fnos-' + name)
    }
    expect(volumes).not.toContain(base + 'backups:/app/backups')
  } else {
    expect(volumes).toContain(base + 'backups:/app/backups')
    expect(config.volumes).toHaveProperty(base + 'backups')
  }
  for (const service of Object.keys(config.services)) {
    if (service !== backend) expect(JSON.stringify(config.services[service].volumes ?? [])).not.toContain('/app/backups')
  }
})

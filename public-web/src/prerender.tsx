import { readFileSync, writeFileSync, mkdirSync } from 'node:fs'
import { resolve } from 'node:path'
import { renderToString } from 'react-dom/server'
import App from './App'
import { pages, getPage } from './content/pages'
import { site } from './config/site'

// No backend configuration is loaded here. Only explicit, public VITE_* values.
const template = readFileSync(resolve('dist/index.html'), 'utf8')
const escape = (value: string) => value.replace(/[&<>"']/g, char => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[char]!)
for (const path of [...pages.map(page => page.path), '/404']) {
  const page = getPage(path)
  const canonical = site.url ? `${site.url}${path === '/' ? '/' : path}` : null
  const title = `${page.title} | BiConnect`
  const robots = !site.url || path === '/404' ? 'noindex, nofollow' : 'index, follow'
  const meta = `<meta name="description" content="${escape(page.description)}" />
    <meta name="robots" content="${robots}" />
    <meta property="og:type" content="website" />
    <meta property="og:locale" content="id_ID" />
    <meta property="og:site_name" content="BiConnect" />
    <meta property="og:title" content="${escape(title)}" />
    <meta property="og:description" content="${escape(page.description)}" />
    <meta name="twitter:card" content="summary_large_image" />
    <meta property="og:image:width" content="1200" /><meta property="og:image:height" content="630" />
    <meta property="og:image:alt" content="BiConnect — Sambung internet. Lanjutkan harimu." />
    ${canonical ? `<link rel="canonical" href="${escape(canonical)}" /><meta property="og:url" content="${escape(canonical)}" /><meta property="og:image" content="${escape(site.url!)}/og-cover.png" />` : '<meta property="og:image" content="/og-cover.png" />'}`
  const html = template.replace(/<title>.*?<\/title>/, `<title>${escape(title)}</title>`)
    .replace('<!--page-meta-->', meta).replace('<!--app-html-->', renderToString(<App path={path} />))
  const target = path === '/404' ? resolve('dist/404.html') : resolve('dist', `.${path}`, 'index.html')
  mkdirSync(resolve(target, '..'), { recursive: true })
  writeFileSync(target, html)
}
const sitemap = site.url ? pages.map(page => `<url><loc>${escape(site.url! + page.path)}</loc></url>`).join('') : ''
writeFileSync('dist/sitemap.xml', `<?xml version="1.0" encoding="UTF-8"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">${sitemap}</urlset>`)
writeFileSync('dist/robots.txt', site.url ? `User-agent: *\nAllow: /\nSitemap: ${site.url}/sitemap.xml\n` : 'User-agent: *\nDisallow: /\n')
writeFileSync('dist/font-licenses.txt', ['dm-sans', 'plus-jakarta-sans'].map(name => `${name}\n\n${readFileSync(resolve('node_modules/@fontsource', name, 'LICENSE'), 'utf8')}`).join('\n\n---\n\n'))
console.log(`Prerendered ${pages.length} pages + 404. Indexing: ${site.url ? 'enabled for configured domain' : 'disabled until VITE_SITE_URL is configured'}.`)

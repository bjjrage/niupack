import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { SearchDiscoveryService } from '@/lib/discovery/search-discovery';
import DiscoveryPage from '@/app/(dashboard)/visibility/discovery/page';

const site = 'https://niupack.com.py/';
const html = `<html><head><title>NIUPACK</title><meta name="description" content="Envases" />
<meta name="viewport" content="width=device-width" /><link rel="canonical" href="${site}" />
<link rel="alternate" hreflang="es" href="${site}" />
<script type="application/ld+json">{"@graph":[{"@type":"Organization"},{"@type":"WebSite"}]}</script>
</head><body><h1>Envases</h1><img src="decor.png" alt="" /><a href="/contacto">Contacto</a></body></html>`;
const robots = `User-agent: OAI-SearchBot\nAllow: /\n\nSitemap: ${site}sitemap.xml`;
const sitemap = `<urlset><url><loc>${site}</loc></url></urlset>`;
function mockSite(page: () => Promise<Response>, assetsFail = false) {
  vi.stubGlobal('fetch', vi.fn(async (url: string) => {
    if (url.endsWith('robots.txt') || url.endsWith('sitemap.xml')) {
      if (assetsFail) throw new TypeError('Network failure');
      return new Response(url.endsWith('robots.txt') ? robots : sitemap);
    }
    return page();
  }));
}
afterEach(() => { vi.unstubAllGlobals(); vi.unstubAllEnvs(); vi.useRealTimers(); });

describe('Discovery reports only verified evidence', () => {
  it('does not invent missing SEO tags after a network failure', async () => {
    mockSite(async () => { throw new TypeError('Network failure'); });
    const check = await SearchDiscoveryService.checkDomain(site);
    expect(check.html_verified).toBe(false);
    expect(check.unverified_checks).toContain('title');
    expect(check.unverified_checks).toContain('noindex_nofollow_absent');
    expect(check.warnings.some(w => /Falta|No se detectó|No se detectaron/.test(w))).toBe(false);
    expect(check.fetch_error).toContain('conexión');
    expect(check.technical_checks.robots_txt).toBe(true);
  });
  it.each([403, 500])('does not audit the HTTP %i error document as the site', async (status) => {
    mockSite(async () => new Response('<html><h1>Error</h1></html>', { status }));
    const check = await SearchDiscoveryService.checkDomain(site);
    expect(check.html_verified).toBe(false);
    expect(check.h1_count).toBe(0);
    expect(check.fetch_error).toBe(`HTTP ${status}`);
  });
  it('does not audit a 200 JSON response as HTML', async () => {
    mockSite(async () => new Response('{"ok":true}'));
    expect((await SearchDiscoveryService.checkDomain(site)).html_verified).toBe(false);
  });
  it('verifies actual HTML, same-domain canonical and decorative alt', async () => {
    mockSite(async () => new Response(html));
    const check = await SearchDiscoveryService.checkDomain(site);
    expect(check.html_verified).toBe(true);
    expect(check.title).toBe('NIUPACK');
    expect(check.canonical_classification).toBe('LIVE_SITE');
    expect(check.images_missing_alt).toBe(0);
    expect(check.unverified_checks).toEqual([]);
    expect(check.overall_status).toBe('GREEN');
    expect(fetch).toHaveBeenCalledWith(site, expect.objectContaining({ headers: { 'User-Agent': 'NIU-Intelligence-OS/1.0' }, cache: 'no-store' }));
  });
  it('still reports genuinely missing title in retrieved HTML', async () => {
    mockSite(async () => new Response('<html><body><h1>Envases</h1></body></html>'));
    const check = await SearchDiscoveryService.checkDomain(site);
    expect(check.unverified_checks).not.toContain('title');
    expect(check.warnings).toContain('Falta la etiqueta <title>.');
  });
  it('does not claim crawler access is verified if robots cannot be retrieved', async () => {
    mockSite(async () => new Response(html), true);
    const check = await SearchDiscoveryService.checkDomain(site);
    expect(check.unverified_checks).toEqual(expect.arrayContaining(['robots_txt', 'sitemap_xml', 'oai_searchbot_allowed', 'sitemap_urls']));
  });
  it('bounds the request and reports a timeout', async () => {
    vi.useFakeTimers();
    vi.stubGlobal('fetch', vi.fn((_url, options) => new Promise((_resolve, reject) => {
      options.signal.addEventListener('abort', () => reject(new Error('Aborted')));
    })));
    const pending = SearchDiscoveryService.checkDomain(site);
    await vi.advanceTimersByTimeAsync(10000);
    expect((await pending).fetch_error).toContain('10 s');
  });
  it('renders unknown checks without corrective instructions for nonexistent defects', async () => {
    vi.stubEnv('PUBLIC_SITE_URL', site);
    mockSite(async () => { throw new TypeError('Network failure'); }, true);
    const markup = renderToStaticMarkup(await DiscoveryPage());
    expect(markup).toContain('Sin comprobar');
    expect(markup).not.toContain('Agregá un título');
    expect(markup).not.toContain('Sin title');
    expect(markup).not.toContain('Future domain readiness');
    expect(markup).not.toContain('Permitido por robots.txt');
    expect(markup).toContain('Ejecutar análisis');
  });
});

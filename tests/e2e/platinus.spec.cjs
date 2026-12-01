const fs = require('node:fs/promises');
const {execFileSync} = require('node:child_process');
const {expect, test} = require('@playwright/test');

test.beforeEach(async ({page}) => {
  // Las hojas y scripts exactos se sirven desde las dependencias locales.
  await page.route(/^https?:\/\//, async route => {
    const url = new URL(route.request().url());
    if (url.origin === 'http://127.0.0.1:8328') return route.continue();
    if (url.hostname === 'unpkg.com' && url.pathname.includes('/dist/')) {
      const lib = url.pathname.includes('leaflet-draw') ? 'leaflet-draw' : 'leaflet';
      return route.fulfill({path: require.resolve(`${lib}/dist/${url.pathname.split('/dist/')[1]}`)});
    }
    return route.fulfill({status: 204});
  });
});

async function buscar(page) {
  await page.goto('/');
  await page.locator('#q').fill('Bulevar Prueba');
  await page.locator('#go').click();
  await expect(page.locator('#results h3')).toHaveText('Bulevar Prueba');
}

async function descargar(page, control, extension) {
  const evento = page.waitForEvent('download');
  await control.click();
  const archivo = await evento;
  expect(archivo.suggestedFilename()).toMatch(new RegExp(`\\.${extension}$`));
  return archivo.path();
}

test('busca, dibuja el corredor, procesa tres vialidades y corrige un ancho', async ({page}) => {
  await buscar(page);
  expect(await page.evaluate(() => gNeta.getLayers().length)).toBeGreaterThan(0);
  expect(await page.evaluate(() => gMk.getLayers().length)).toBe(2);
  await page.locator('#lote').fill('Avenida Acanto\nCalle Magnolio');
  await page.locator('#go').click();
  await expect(page.locator('#barraLote')).toBeVisible();
  await expect(page.locator('#results h3')).toHaveText(['Bulevar Prueba', 'Avenida Acanto', 'Calle Magnolio']);
  await page.locator('#lote').clear();
  await page.locator('#go').click();
  await expect(page.locator('#results h3')).toHaveCount(1);
  const ancho = page.locator('input[data-seg]').first();
  await ancho.fill(String(Number(await ancho.inputValue()) + 1));
  await page.locator('[data-recalc]').click();
  await expect(page.getByText('Automático vs corregido', {exact: true})).toBeVisible();
});

test('mide un GeoTIFF, muestra capas y calcula presupuesto', async ({page, request}) => {
  await page.goto('/');
  await page.locator('#modo').selectOption('medicion');
  const foto = await request.get('/__fixture/ortofoto');
  expect(foto.ok()).toBeTruthy();
  await page.locator('#archivoOrtofoto').setInputFiles({
    name: 'sintetica.tif', mimeType: 'image/tiff', buffer: await foto.body(),
  });
  await page.locator('#fuenteOrtofoto').fill('Prueba sintética');
  await page.locator('#licenciaOrtofoto').fill('CC0');
  await page.locator('#subirOrtofoto button').click();
  await expect(page.locator('#statusOrtofoto')).toHaveText('Ortofoto registrada.');
  await page.locator('#q').fill('Bulevar Prueba');
  await page.locator('#go').click();
  await expect(page.locator('#capasMedicion')).toBeVisible();
  await expect(page.locator('#capa-asfalto')).toBeEnabled();
  await page.locator('#capa-asfalto').uncheck();
  expect(await page.evaluate(() => map.hasLayer(gruposMedicion.asfalto))).toBe(false);
  await page.locator('#capa-asfalto').check();
  for (const [campo, valor] of Object.entries({
    porcentaje_danado: '20', espesor_cm: '5', densidad_t_m3: '2.35', cuadrillas: '2',
  })) await page.locator(`#programaForm [name="${campo}"]`).fill(valor);
  await page.locator('#calcularPrograma').click();
  await expect(page.locator('#tablaPrograma tfoot')).toContainText('Total');
  await expect(page.locator('#estadoPrograma')).toContainText('Medición IA');
});

test('versiona proyectos y lee Excel, CSV, GeoJSON, KML y PDF descargados', async ({page}) => {
  await buscar(page);
  await page.locator('#nombreProyecto').fill('Proyecto de verificación');
  await page.locator('#guardarNuevo').click();
  await expect(page.locator('#versionProyecto')).toHaveText('Versión guardada: 1');
  await page.locator('#nombreProyecto').fill('Segunda versión');
  await page.locator('#save').click();
  await expect(page.locator('#versionProyecto')).toHaveText('Versión guardada: 2');
  await page.locator('#historialServidor summary').click();
  await page.locator('#restaurarProyecto').click();
  await expect(page.locator('#versionProyecto')).toHaveText('Versión guardada: 3');
  await expect(page.locator('#nombreProyecto')).toHaveValue('Proyecto de verificación');

  const expectativa = {csv: /vialidad,id,sentido/, geojson: /"FeatureCollection"/, kml: /<Polygon>/};
  for (const [formato, expresion] of Object.entries(expectativa)) {
    const archivo = await descargar(page, page.locator(`[data-fmt="${formato}"]`), formato);
    expect(await fs.readFile(archivo, 'utf8')).toMatch(expresion);
  }
  const excel = await descargar(page, page.locator('[data-fmt=xlsx]'), 'xlsx');
  const libro = execFileSync('python', [
    '-c', 'import sys, zipfile; print(zipfile.ZipFile(sys.argv[1]).read("xl/workbook.xml").decode())', excel,
  ], {encoding: 'utf8'});
  expect(libro).toContain('Segmentos');
  const pdf = await descargar(page, page.locator('#reporteProyecto'), 'pdf');
  expect((await fs.readFile(pdf)).subarray(0, 8).toString()).toMatch(/^%PDF-/);
});

test('vista móvil de 390 por 844 sin desbordamiento horizontal', async ({page}) => {
  await page.setViewportSize({width: 390, height: 844});
  await buscar(page);
  const medidas = await page.evaluate(() => [document.documentElement.scrollWidth, window.innerWidth]);
  expect(medidas[0]).toBeLessThanOrEqual(medidas[1]);
});

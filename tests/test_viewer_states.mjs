/**
 * Real-browser test for the 3D model viewer: failure states, read-only
 * traffic, ordering, the identity transform, phone layout, bounded GPU
 * geometry and the studio File-menu link.  Harness: `viewer_harness.mjs`.
 */

import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';

import {
  ALLOWED_STATIC,
  ROOT,
  VIEWER_PAGE,
  assertNoErrors,
  labelOf,
  readState,
  recordConsoleError,
  sleep,
  unique,
  waitForModel,
  waitForReady,
  waitForStatus,
  withViewer,
  syntheticModels,
  viewerSuite,
} from './viewer_harness.mjs';

// `page.evaluate` / `page.waitForFunction` callbacks run inside Chromium.
/* global document, window */

viewerSuite('the model viewer page handles failures, layout and the studio link', async ({ t, browser, base, presets, count, labels, defaultIndex, wrap }) => {
  await t.test('a failed presets API shows an error and Retry recovers', async () => {
    let failing = true;
    await withViewer(
      browser,
      base,
      {
        route: (page) =>
          page.route('**/api/presets', (route) =>
            failing
              ? route.fulfill({
                  status: 500,
                  contentType: 'application/json',
                  body: JSON.stringify({ detail: 'boom' }),
                })
              : route.continue()
          ),
      },
      async ({ page, errors }) => {
        await page.waitForFunction(
          () => /Could not load models/.test(document.querySelector('#viewer-status').textContent),
          null,
          { timeout: 30_000 }
        );
        assert.equal(await page.isVisible('#viewer-retry'), true, 'Retry must be offered');
        assert.equal(await page.isDisabled('#viewer-prev'), true);
        assert.equal(await page.isDisabled('#viewer-next'), true);
        assert.equal(await page.isDisabled('#viewer-select'), true);
        assert.equal((await readState(page)).count, 0);
        assert.equal(errors.page.length, 0, `no pageerror on the API failure: ${errors.page}`);
        assert.equal(
          errors.console.length,
          0,
          `no console.error on the API failure: ${errors.console}`
        );

        failing = false;
        await page.click('#viewer-retry');
        await waitForReady(page);
        await waitForModel(page, defaultIndex, labels[defaultIndex]);
        assert.equal(await page.isVisible('#viewer-retry'), false, 'Retry hides after success');
        assert.equal(await page.isDisabled('#viewer-next'), false);
        assertNoErrors(errors);
      }
    );
  });

  await t.test('an empty preset list is reported and the arrows do nothing', async () => {
    await withViewer(
      browser,
      base,
      {
        route: (page) =>
          page.route('**/api/presets', (route) =>
            route.fulfill({
              status: 200,
              contentType: 'application/json',
              body: JSON.stringify({ presets: [] }),
            })
          ),
      },
      async ({ page, errors }) => {
        await waitForStatus(page, 'No models found');
        const before = await readState(page);
        assert.equal(before.count, 0);
        assert.equal(before.index, -1);
        for (const key of ['ArrowRight', 'ArrowLeft', 'ArrowDown', 'ArrowUp', 'Home', 'End']) {
          await page.keyboard.press(key);
        }
        await sleep(300);
        const after = await readState(page);
        assert.equal(after.index, -1, 'the arrows do nothing without models');
        assert.equal(after.count, 0);
        assert.equal(await page.isDisabled('#viewer-prev'), true);
        assert.equal(await page.isDisabled('#viewer-next'), true);
        assertNoErrors(errors);
      }
    );
  });

  await t.test('one 404 model shows its error and cycling continues', async () => {
    // Four models, so the one after the broken model is fetched fresh rather
    // than coming back from the cache as the already-shown default.
    const models = await syntheticModels(base, 4, 'broken');
    const brokenIndex = 1;
    const broken = models.list[brokenIndex];
    const nextIndex = 2;
    const labels = models.labels;
    await withViewer(
      browser,
      base,
      {
        route: (page) =>
          models.install(page, {
            stl: (route, id, serve) =>
              id === broken.id
                ? route.fulfill({ status: 404, contentType: 'text/plain', body: 'not found' })
                : serve(route),
          }),
      },
      async ({ page, errors }) => {
        await waitForReady(page);
        await waitForModel(page, 0, labels[0]);
        await page.keyboard.press('ArrowRight');
        await page.waitForFunction(
          (label) => {
            const text = document.querySelector('#viewer-status').textContent;
            return text.includes('Could not load') && text.includes(label);
          },
          labelOf(broken),
          { timeout: 30_000 }
        );
        const failed = await readState(page);
        assert.equal(failed.index, brokenIndex);
        assert.equal(failed.mesh.visible, false, 'the failed model is not left in the scene');
        assert.match(failed.status, /404/, 'the error names the HTTP status');

        await page.keyboard.press('ArrowRight');
        await waitForModel(page, nextIndex, labels[nextIndex]);
        const recovered = await readState(page);
        assert.equal(recovered.mesh.visible, true, 'the next model loads normally');
        assertNoErrors(errors);
      }
    );
  });

  await t.test('every request is a read-only GET and the viewer never polls', async () => {
    const requests = [];
    await withViewer(
      browser,
      base,
      {
        observe: (page) =>
          page.on('request', (request) => {
            requests.push({
              method: request.method(),
              path: new URL(request.url()).pathname,
            });
          }),
      },
      async ({ page, errors }) => {
        await waitForReady(page);
        await page.keyboard.press('Home');
        await waitForModel(page, 0, labels[0]);
        for (let index = 1; index < count; index += 1) {
          await page.keyboard.press('ArrowRight');
          await waitForModel(page, index, labels[index]);
        }
        const apiBefore = requests.filter((entry) => entry.path === '/api/presets').length;
        await sleep(5_000);
        const apiAfter = requests.filter((entry) => entry.path === '/api/presets').length;
        assert.equal(apiBefore, 1, 'the list is fetched once');
        assert.equal(apiAfter, 1, 'no polling: no second /api/presets request after 5 s');

        for (const entry of requests) {
          assert.equal(entry.method, 'GET', `unexpected ${entry.method} ${entry.path}`);
          assert.ok(
            ALLOWED_STATIC.has(entry.path) ||
              entry.path.startsWith('/vendor/') ||
              entry.path.startsWith('/presets/'),
            `unexpected request ${entry.method} ${entry.path}`
          );
        }
        assert.ok(
          unique(requests.map((entry) => entry.path)).length > 3,
          'the viewer loaded its own assets, the list and presets'
        );
        assertNoErrors(errors);
      }
    );
  });

  await t.test('scans follow the bundled presets and a new scan needs a reload', async () => {
    const scan = {
      id: 'scan_20261209T120000Z_abc123',
      slug: 'scan_20261209T120000Z_abc123',
      label: 'Scan 2026-12-09 12:00',
      path: '/presets/scan_20261209T120000Z_abc123.stl',
      default: false,
    };
    const stl = fs.readFileSync(path.join(ROOT, 'presets', `${presets[0].id}.stl`));
    let served = presets;
    await withViewer(
      browser,
      base,
      {
        route: async (page) => {
          await page.route('**/api/presets', (route) =>
            route.fulfill({
              status: 200,
              contentType: 'application/json',
              body: JSON.stringify({ presets: served }),
            })
          );
          await page.route('**/presets/scan_*.stl', (route) =>
            route.fulfill({ status: 200, contentType: 'model/stl', body: stl })
          );
        },
      },
      async ({ page, errors }) => {
        await waitForReady(page);
        await page.keyboard.press('Home');
        await waitForModel(page, 0, labels[0]);
        const visited = [labels[0]];
        for (let index = 1; index < count; index += 1) {
          await page.keyboard.press('ArrowRight');
          await waitForModel(page, index, labels[index]);
          visited.push(labels[index]);
        }
        assert.deepEqual(visited, labels, 'cycling follows the API order unchanged');

        served = [...presets, scan];
        await page.reload({ waitUntil: 'load' });
        await waitForReady(page);
        assert.equal((await readState(page)).count, count + 1, 'the new scan appears after a reload');
        const options = await page.$$eval('#viewer-select option', (nodes) =>
          nodes.map((node) => node.value)
        );
        assert.equal(options.at(-1), scan.id, 'the scan is listed last');
        assertNoErrors(errors);
      }
    );
  });

  await t.test('the mesh transform is the identity for every preset', async () => {
    await withViewer(browser, base, {}, async ({ page, errors }) => {
      await waitForReady(page);
      for (let index = 0; index < count; index += 1) {
        await page.keyboard.press(index === 0 ? 'Home' : 'ArrowRight');
        await waitForModel(page, index, labels[index]);
        const { mesh } = await readState(page);
        assert.deepEqual(mesh.position, [0, 0, 0], `${labels[index]} position`);
        assert.deepEqual(mesh.rotation, [0, 0, 0], `${labels[index]} rotation`);
        assert.deepEqual(mesh.scale, [1, 1, 1], `${labels[index]} scale`);
        assert.equal(mesh.visible, true);
      }
      assertNoErrors(errors);
    });
  });

  await t.test('375 px phone width has no horizontal overflow and 44 px controls', async () => {
    await withViewer(
      browser,
      base,
      {
        contextOptions: {
          viewport: { width: 375, height: 700 },
          hasTouch: true,
          isMobile: true,
        },
      },
      async ({ page, errors }) => {
        await waitForReady(page);
        await sleep(300);
        assert.equal(
          await page.evaluate(() => window.matchMedia('(pointer: coarse)').matches),
          true,
          'the phone context must report a coarse pointer'
        );
        const layout = await page.evaluate(() => ({
          innerWidth: window.innerWidth,
          scrollWidth: document.documentElement.scrollWidth,
          controls: [
            '#viewer-prev',
            '#viewer-next',
            '#viewer-select',
            '#viewer-reset',
            '#viewer-light',
            '#viewer-studio',
          ].map((selector) => {
            const element = document.querySelector(selector);
            const rect = element.getBoundingClientRect();
            return {
              id: element.id,
              x: rect.x,
              right: rect.right,
              width: rect.width,
              height: rect.height,
            };
          }),
        }));
        assert.ok(
          layout.scrollWidth <= layout.innerWidth + 1,
          `no horizontal scroll: scrollWidth ${layout.scrollWidth} > innerWidth ${layout.innerWidth}`
        );
        for (const control of layout.controls) {
          assert.ok(
            control.width >= 44 && control.height >= 44,
            `${control.id} is ${control.width}x${control.height}; coarse controls need 44x44`
          );
          assert.ok(control.x >= -0.5, `${control.id} starts off-screen`);
          assert.ok(
            control.right <= layout.innerWidth + 0.5,
            `${control.id} overflows the ${layout.innerWidth} px viewport`
          );
        }
        assertNoErrors(errors);
      }
    );
  });

  await t.test('the studio File menu opens the viewer without disturbing the studio', async () => {
    const context = await browser.newContext();
    const page = await context.newPage();
    const errors = { console: [], page: [] };
    page.on('console', (message) => recordConsoleError(errors, message));
    page.on('pageerror', (error) => errors.page.push(error.message));
    try {
      await page.goto(`${base}/`, { waitUntil: 'load' });
      await page.waitForFunction(
        // The studio has loaded the preset list: one option per listed preset.
        (expected) => document.querySelectorAll('#preset-select option').length >= expected,
        count,
        { timeout: 30_000 }
      );

      const link = await page.evaluate(() => {
        const anchor = document.querySelector('#menu-viewer');
        return anchor && {
          tag: anchor.tagName,
          href: anchor.getAttribute('href'),
          target: anchor.getAttribute('target'),
          rel: anchor.getAttribute('rel'),
          role: anchor.getAttribute('role'),
          className: anchor.className,
          inFile: Boolean(document.querySelector('#menu-file #menu-viewer')),
          inPresets: Boolean(document.querySelector('#menu-presets #menu-viewer')),
        };
      });
      assert.ok(link, '#menu-viewer must exist after the presets load');
      assert.equal(link.tag, 'A');
      assert.equal(link.href, '/viewer.html');
      assert.equal(link.target, '_blank');
      assert.equal(link.rel, 'noopener');
      assert.equal(link.role, 'menuitem');
      assert.ok(link.className.includes('menu-option'));
      assert.equal(link.inFile, true, 'the item is inside #menu-file');
      assert.equal(link.inPresets, false, 'the item is never inside #menu-presets');

      await page.click('[data-menu="file"]');
      assert.equal(await page.isVisible('#menu-file'), true, 'the File menu opens');
      await page.keyboard.press('Escape');
      assert.equal(await page.isVisible('#menu-file'), false, 'Escape closes the File menu');

      await page.click('[data-menu="file"]');
      await page.click('.titlebar-text');
      assert.equal(await page.isVisible('#menu-file'), false, 'an outside click closes the File menu');

      const snapshot = () =>
        page.evaluate(() => ({
          status: document.querySelector('#status-text').textContent,
          state: document.querySelector('#status-state').textContent,
          hint: document.querySelector('#sculpt-hint').textContent,
          preset: document.querySelector('#preset-select').value,
          canvas: Boolean(document.querySelector('#viewport canvas')),
        }));
      const before = await snapshot();

      await page.click('[data-menu="file"]');
      const [viewerPage] = await Promise.all([
        context.waitForEvent('page'),
        page.click('#menu-viewer'),
      ]);
      await viewerPage.waitForLoadState('load');
      assert.equal(viewerPage.url(), `${base}${VIEWER_PAGE}`, 'the link opens /viewer.html');

      const after = await snapshot();
      assert.deepEqual(after, before, 'the studio DOM is unchanged by opening the viewer');
      assert.equal(
        await page.evaluate(() => document.querySelector('#menu-file').hidden),
        true,
        'the File menu closes after the item is chosen'
      );
      assert.equal(
        await page.evaluate(() => Boolean(document.querySelector('#menu-file #menu-viewer'))),
        true,
        'the item survives the preset menu rebuild'
      );
      assertNoErrors(errors);
    } finally {
      await context.close();
    }
  });

  await t.test('cycling past the cache capacity keeps GPU geometry bounded', async () => {
    // Nine distinct models, more than the 5-entry cache.  Each one is the real
    // head_2 STL under a fake id, so every step uploads a new geometry.
    const stl = Buffer.from(await (await fetch(`${base}/presets/head_2.stl`)).arrayBuffer());
    const fake = Array.from({ length: 9 }, (_, n) => ({
      id: `leak_${n}`,
      slug: `leak_${n}`,
      label: `Leak ${n}`,
      path: `/presets/leak_${n}.stl`,
      default: n === 0,
    }));
    await withViewer(
      browser,
      base,
      {
        route: async (page) => {
          await page.route('**/api/presets', (route) =>
            route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({ presets: fake }) })
          );
          await page.route('**/presets/leak_*.stl', (route) =>
            route.fulfill({ status: 200, contentType: 'model/stl', body: stl })
          );
        },
      },
      async ({ page, errors }) => {
        await waitForReady(page);
        for (let n = 1; n <= fake.length; n += 1) {
          await page.keyboard.press('ArrowRight');
          const index = n % fake.length;
          await waitForModel(page, index, fake[index].label);
        }
        // three counts geometries uploaded to the GPU and not yet disposed.
        const live = await page.evaluate(() => window.__viewer.geometries);
        assert.ok(Number.isInteger(live), `__viewer.geometries must be a count, got ${live}`);
        assert.ok(live <= 6, `at most the 5 cached geometries plus the displayed one stay live, got ${live}`);
        assertNoErrors(errors);
      }
    );
  });

  await t.test('Model Manager separates categories and supports import, rename, delete and read-only mode', async () => {
    const stl = fs.readFileSync(path.join(ROOT, 'presets', `${presets[0].id}.stl`));
    let models = [
      ...presets,
      {
        id: 'scan_20261210T120000Z_abc123',
        slug: 'scan_20261210T120000Z_abc123',
        label: 'Greg Scan',
        path: '/presets/scan_20261210T120000Z_abc123.stl',
        default: false,
        category: 'scan',
        mutable: true,
      },
      {
        id: 'import_20261210T120500Z_bust_def456',
        slug: 'import_20261210T120500Z_bust_def456',
        label: 'Custom Bust',
        path: '/presets/import_20261210T120500Z_bust_def456.stl',
        default: false,
        category: 'imported',
        mutable: true,
      },
    ];
    let writable = true;
    const calls = [];

    await withViewer(
      browser,
      base,
      {
        route: async (page) => {
          await page.route('**/api/presets', (route) =>
            route.fulfill({
              status: 200,
              contentType: 'application/json',
              body: JSON.stringify({ presets: models, models_writable: writable }),
            })
          );
          await page.route('**/presets/scan_*.stl', (route) =>
            route.fulfill({ status: 200, contentType: 'model/stl', body: stl })
          );
          await page.route('**/presets/import_*.stl', (route) =>
            route.fulfill({ status: 200, contentType: 'model/stl', body: stl })
          );
          await page.route('**/api/models', (route) => {
            if (route.request().method() !== 'POST') return route.continue();
            const filename = route.request().headers()['x-filename'] || 'upload.stl';
            calls.push({ method: 'POST', filename });
            const created = {
              id: 'import_20261210T121000Z_new_999999',
              slug: 'import_20261210T121000Z_new_999999',
              label: filename.replace(/\.[^.]+$/, ''),
              path: '/presets/import_20261210T121000Z_new_999999.stl',
              default: false,
              category: 'imported',
              mutable: true,
            };
            models = [...models, created];
            return route.fulfill({
              status: 201,
              contentType: 'application/json',
              body: JSON.stringify(created),
            });
          });
          await page.route('**/api/models/*', (route) => {
            const method = route.request().method();
            const id = decodeURIComponent(new URL(route.request().url()).pathname.split('/').pop());
            if (method === 'PATCH') {
              const payload = JSON.parse(route.request().postData() || '{}');
              calls.push({ method: 'PATCH', id, label: payload.label });
              models = models.map((item) =>
                item.id === id ? { ...item, label: payload.label } : item
              );
              const updated = models.find((item) => item.id === id);
              return route.fulfill({
                status: 200,
                contentType: 'application/json',
                body: JSON.stringify(updated),
              });
            }
            if (method === 'DELETE') {
              calls.push({ method: 'DELETE', id });
              models = models.filter((item) => item.id !== id);
              return route.fulfill({
                status: 200,
                contentType: 'application/json',
                body: JSON.stringify({ deleted: id }),
              });
            }
            return route.continue();
          });
        },
      },
      async ({ page, errors }) => {
        await waitForReady(page);
        assert.equal(await page.title(), 'Model Manager');

        const groups = await page.$$eval('#manager-list .manager-group-label', (nodes) =>
          nodes.map((node) => node.textContent)
        );
        assert.deepEqual(groups, ['Bundled Presets', 'Face Scans', 'Imported Models']);

        // Bundled presets have no rename or delete buttons.
        assert.equal(
          await page.locator(`[data-manager-rename="${presets[0].id}"]`).count(),
          0,
          'bundled presets must not offer Rename'
        );
        assert.equal(
          await page.locator(`[data-manager-delete="${presets[0].id}"]`).count(),
          0,
          'bundled presets must not offer Delete'
        );

        // Selecting a user model in the manager previews it in the 3D stage.
        await page.click('[data-manager-select="import_20261210T120500Z_bust_def456"]');
        await waitForModel(page, models.length - 1, 'Custom Bust');

        // Inline rename updates the model and does not trigger viewer light/reset shortcuts.
        const lightBefore = (await readState(page)).light;
        await page.click('[data-manager-rename="import_20261210T120500Z_bust_def456"]');
        assert.equal(await page.isVisible('#manager-rename-row'), true);
        await page.fill('#manager-rename-input', 'Royal Bust');
        await page.click('#manager-rename-save');
        await waitForModel(page, models.length - 1, 'Royal Bust');
        assert.equal((await readState(page)).light, lightBefore, 'typing r/l in rename never steps light');

        // Import uploads via POST /api/models and selects the created model.
        const importedIndex = models.length;
        await page.setInputFiles('#manager-file-input', {
          name: 'studio_hero.stl',
          mimeType: 'model/stl',
          buffer: stl,
        });
        await waitForModel(page, importedIndex, 'studio_hero');

        // Delete confirms, removes the entry, and selects another model cleanly.
        page.once('dialog', (dialog) => dialog.accept());
        await page.click('[data-manager-delete="import_20261210T121000Z_new_999999"]');
        await waitForReady(page);
        await page.waitForFunction(
          () => !document.querySelector('[data-model-id="import_20261210T121000Z_new_999999"]'),
          null,
          { timeout: 10_000 }
        );

        assert.deepEqual(
          calls.map((c) => c.method),
          ['PATCH', 'POST', 'DELETE']
        );

        // Read-only mode disables Import, Rename and Delete and shows the notice.
        writable = false;
        await page.click('#manager-refresh-btn');
        await waitForReady(page);
        assert.equal(await page.isDisabled('#manager-import-btn'), true);
        assert.equal(
          await page.isDisabled('[data-manager-rename="scan_20261210T120000Z_abc123"]'),
          true
        );
        assert.equal(
          await page.isDisabled('[data-manager-delete="scan_20261210T120000Z_abc123"]'),
          true
        );
        assert.match(await page.textContent('#manager-message'), /read-only/i);
        assertNoErrors(errors);
      }
    );
  });
});

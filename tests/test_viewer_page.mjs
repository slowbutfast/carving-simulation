/**
 * Real-browser test for the 3D model viewer: serving, rendering, cycling,
 * the deep link, orbit and reset, and the light.  Harness: `viewer_harness.mjs`.
 */

import assert from 'node:assert/strict';

import {
  VIEWER_PAGE,
  assertNoErrors,
  distance,
  labelOf,
  readState,
  sleep,
  waitForModel,
  waitForReady,
  withViewer,
  syntheticModels,
  viewerSuite,
} from './viewer_harness.mjs';

// `page.evaluate` / `page.waitForFunction` callbacks run inside Chromium.
/* global document, window */

viewerSuite('the model viewer page renders and cycles models in a headless browser', async ({ t, browser, base, presets, count, labels, defaultIndex, wrap }) => {
  await t.test('the page is served and shows the default preset', async () => {
    // The page itself: a static file, not a server route.
    const response = await fetch(`${base}${VIEWER_PAGE}`);
    assert.equal(response.status, 200, 'GET /viewer.html must return HTTP 200');
    assert.match(
      response.headers.get('content-type') || '',
      /text\/html/,
      'the viewer must be served as HTML'
    );
    const html = await response.text();
    assert.ok(
      html.includes('"three": "/vendor/build/three.module.js"'),
      'the import map must map three to the vendored module'
    );
    assert.ok(
      html.includes('"three/addons/": "/vendor/examples/jsm/"'),
      'the import map must map three/addons/ to the vendored examples'
    );

    await withViewer(browser, base, {}, async ({ page, errors }) => {
      await waitForReady(page);
      const state = await readState(page);
      assert.equal(state.count, count, 'the list length reaches #viewer-stage');
      assert.equal(state.index, defaultIndex, 'the default:true preset is shown first');
      assert.equal(state.light, 0, 'the light starts at step 0');
      assert.equal(state.mesh.visible, true, 'the default mesh is visible');

      const expected = presets[defaultIndex];
      assert.match(
        state.status,
        new RegExp(`^${defaultIndex + 1} / ${count}\\s{2}`),
        `the status must start with the position, got ${JSON.stringify(state.status)}`
      );
      assert.ok(state.status.includes(labelOf(expected)), 'the status names the preset');
      assert.match(state.status, /\d+ faces\s{2}[\d.]+ x [\d.]+ x [\d.]+ mm$/, state.status);

      assert.equal(await page.isVisible('#viewer-note'), true, '#viewer-note is visible');
      const note = await page.textContent('#viewer-note');
      assert.match(note, /raw preset/, 'the note says the model is the raw preset');
      assert.match(note, /scales and slices/, 'the note says the carve scales and slices it');
      assert.equal(await page.getAttribute('#viewer-studio', 'href'), '/');
      assert.equal(await page.textContent('#viewer-studio'), 'Open Studio');

      const hint = await page.textContent('#viewer-hint');
      for (const token of ['Left', 'Right', 'R', 'L']) {
        assert.ok(hint.includes(token), `the keyboard hint must name ${token}`);
      }

      assert.equal(await page.isDisabled('#viewer-prev'), false, 'Previous is enabled');
      assert.equal(await page.isDisabled('#viewer-next'), false, 'Next is enabled');
      assertNoErrors(errors);
    });
  });

  await t.test('arrow keys, Home and End cycle and wrap', async () => {
    await withViewer(browser, base, {}, async ({ page, errors }) => {
      await waitForReady(page);
      const start = (await readState(page)).index;

      const check = async (index) => {
        await waitForModel(page, index, labels[index]);
        const state = await readState(page);
        assert.equal(state.index, index);
        assert.equal(state.mesh.visible, true);
        assert.match(
          state.status,
          new RegExp(`^${index + 1} / ${count}\\s{2}`),
          `status should read ${index + 1} / ${count}, got ${JSON.stringify(state.status)}`
        );
        assert.ok(state.status.includes(labels[index]), 'the status names the shown preset');
      };

      await page.keyboard.press('ArrowRight');
      await check(wrap(start + 1));
      await page.keyboard.press('ArrowLeft');
      await check(start);
      await page.keyboard.press('End');
      await check(count - 1);
      await page.keyboard.press('ArrowRight');
      await check(0);
      await page.keyboard.press('ArrowLeft');
      await check(count - 1);
      await page.keyboard.press('Home');
      await check(0);
      await page.keyboard.press('ArrowDown');
      await check(1 % count);
      await page.keyboard.press('ArrowUp');
      await check(0);
      assertNoErrors(errors);
    });
  });

  await t.test('the Previous and Next buttons cycle exactly like the arrow keys', async () => {
    await withViewer(browser, base, {}, async ({ page, errors }) => {
      await waitForReady(page);
      const start = (await readState(page)).index;
      const next = wrap(start + 1);
      await page.click('#viewer-next');
      await waitForModel(page, next, labels[next]);
      assert.equal((await readState(page)).index, next, 'Next advances one model');

      const previous = wrap(next - 1);
      await page.click('#viewer-prev');
      await waitForModel(page, previous, labels[previous]);
      assert.equal((await readState(page)).index, previous, 'Previous goes back one model');
      assertNoErrors(errors);
    });
  });

  await t.test('a focused dropdown moves exactly one entry', async () => {
    await withViewer(browser, base, {}, async ({ page, errors }) => {
      await waitForReady(page);
      const start = (await readState(page)).index;
      const expected = wrap(start + 1);
      await page.focus('#viewer-select');
      await page.keyboard.press('ArrowDown');
      await waitForModel(page, expected, labels[expected]);
      await sleep(400);
      const state = await readState(page);
      assert.equal(state.index, expected, 'the window handler must not double-step the select');
      assertNoErrors(errors);
    });
  });

  await t.test('a single-model list ignores the arrows and never pans the camera', async () => {
    const single = { presets: [presets[defaultIndex]] };
    await withViewer(
      browser,
      base,
      {
        route: (page) =>
          page.route('**/api/presets', (route) =>
            route.fulfill({
              status: 200,
              contentType: 'application/json',
              body: JSON.stringify(single),
            })
          ),
      },
      async ({ page, errors }) => {
        await waitForReady(page);
        await sleep(400);
        const before = await readState(page);
        assert.equal(before.count, 1);
        assert.equal(await page.isDisabled('#viewer-prev'), true, 'Previous is disabled');
        assert.equal(await page.isDisabled('#viewer-next'), true, 'Next is disabled');
        for (const key of ['ArrowRight', 'ArrowLeft', 'ArrowDown', 'ArrowUp', 'Home', 'End']) {
          await page.keyboard.press(key);
        }
        await sleep(700);
        const after = await readState(page);
        assert.equal(after.index, 0, 'a single model cannot be cycled');
        assert.ok(
          distance(after.camera.position, before.camera.position) < 1e-9,
          'arrow keys must not move the camera (no listenToKeyEvents)'
        );
        assert.ok(
          distance(after.camera.target, before.camera.target) < 1e-9,
          'arrow keys must not move the orbit target'
        );
        assertNoErrors(errors);
      }
    );
  });

  await t.test('three quick presses with slow STLs land on the third model', async () => {
    // Five models, so the three presses visit three distinct, non-wrapping ones.
    const models = await syntheticModels(base, 5, 'rapid');
    await withViewer(
      browser,
      base,
      {
        route: (page) =>
          models.install(page, {
            stl: async (route, id, serve) => {
              await sleep(350);
              return serve(route);
            },
          }),
      },
      async ({ page, errors }) => {
        await waitForReady(page);
        const start = (await readState(page)).index;
        assert.equal(start, 0, 'the synthetic default is the first model');
        const expected = 3;
        await page.keyboard.press('ArrowRight');
        await page.keyboard.press('ArrowRight');
        await page.keyboard.press('ArrowRight');
        await waitForModel(page, expected, models.labels[expected]);
        // Any superseded response arriving late must not replace the last one.
        await sleep(1_200);
        const state = await readState(page);
        assert.equal(state.index, expected);
        assert.ok(state.status.includes(models.labels[expected]));
        assert.match(state.status, new RegExp(`^${expected + 1} / ${models.list.length}\\s{2}`));
        assertNoErrors(errors);
      }
    );
  });

  await t.test('a deep link opens the named model and an unknown id is reported', async () => {
    const head2Index = presets.findIndex((preset) => preset.id === 'head_2');
    assert.ok(head2Index >= 0, 'head_2 must be a bundled preset for the deep-link test');

    await withViewer(browser, base, { query: '?preset=head_2' }, async ({ page, errors }) => {
      await waitForReady(page);
      await waitForModel(page, head2Index, labels[head2Index]);
      assert.equal((await readState(page)).index, head2Index);
      assertNoErrors(errors);
    });

    await withViewer(browser, base, { query: '?preset=nope' }, async ({ page, errors }) => {
      await waitForReady(page);
      await waitForModel(page, defaultIndex, labels[defaultIndex]);
      const state = await readState(page);
      assert.equal(state.index, defaultIndex, 'an unknown id falls back to the default');
      assert.match(state.status, /nope/, 'the status names the requested model');
      assert.match(state.status, /not found/, 'the status says the requested model was not found');
      assertNoErrors(errors);
    });
  });

  await t.test('a drag orbits, R restores the initial pose', async () => {
    await withViewer(browser, base, {}, async ({ page, errors }) => {
      await waitForReady(page);
      await sleep(400);
      const before = await readState(page);
      const stage = await page.locator('#viewer-stage').boundingBox();
      const centreX = stage.x + stage.width / 2;
      const centreY = stage.y + stage.height / 2;

      await page.mouse.move(centreX, centreY);
      await page.mouse.down();
      await page.mouse.move(centreX + 90, centreY + 35, { steps: 12 });
      await page.mouse.up();
      await page.waitForFunction(
        (position) => {
          const current = window.__viewer.camera.position;
          return Math.hypot(
            current[0] - position[0],
            current[1] - position[1],
            current[2] - position[2]
          ) > 1;
        },
        before.camera.position,
        { timeout: 10_000 }
      );
      await sleep(200);
      const orbited = await readState(page);
      assert.ok(
        distance(orbited.camera.position, before.camera.position) > 1,
        'the drag moved the camera'
      );
      assert.deepEqual(orbited.camera.target, before.camera.target, 'the target did not move');

      await page.keyboard.press('r');
      await page.waitForFunction(
        (position) => {
          const current = window.__viewer.camera.position;
          return Math.hypot(
            current[0] - position[0],
            current[1] - position[1],
            current[2] - position[2]
          ) < 0.01;
        },
        before.camera.position,
        { timeout: 10_000 }
      );
      const reset = await readState(page);
      assert.ok(
        distance(reset.camera.position, before.camera.position) < 0.01,
        'R returns the camera to the initial pose'
      );
      assert.deepEqual(reset.camera.target, before.camera.target);
      assertNoErrors(errors);
    });
  });

  await t.test('L cycles the key light through data-light 1, 2, 3, 0, 1', async () => {
    await withViewer(browser, base, {}, async ({ page, errors }) => {
      await waitForReady(page);
      assert.equal((await readState(page)).light, 0);
      for (const expected of [1, 2, 3, 0, 1]) {
        await page.keyboard.press('l');
        await page.waitForFunction(
          (value) => document.querySelector('#viewer-stage').dataset.light === String(value),
          expected,
          { timeout: 5_000 }
        );
      }
      assertNoErrors(errors);
    });
  });

});

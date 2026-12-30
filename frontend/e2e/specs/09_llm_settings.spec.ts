import { test, expect } from '@playwright/test';

test.describe('Workflow 9: Local LLM (Ollama / LM Studio) Runtime Settings', () => {
  test('should switch to Ollama, test connection, select discovered model, and save', async ({ page }) => {
    await page.route('**/api/v1/settings/llm', async (route) => {
      if (route.request().method() === 'GET') {
        return route.fulfill({
          status: 200,
          contentType: 'application/json',
          body: JSON.stringify({
            provider: 'none',
            model: 'heuristic-offline',
            base_url: null,
            is_configured: false,
            is_local: false,
            has_anthropic_key: false,
            has_openai_key: false,
            supported_providers: ['anthropic', 'lmstudio', 'none', 'ollama', 'openai'],
          }),
        });
      }
      return route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({
          provider: 'ollama',
          model: 'qwen2.5:7b',
          base_url: 'http://localhost:11434/v1',
          is_configured: true,
          is_local: true,
          has_anthropic_key: false,
          has_openai_key: false,
          supported_providers: ['anthropic', 'lmstudio', 'none', 'ollama', 'openai'],
        }),
      });
    });

    await page.route('**/api/v1/settings/llm/test', (route) =>
      route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({
          ok: true,
          provider: 'ollama',
          model: 'llama3.2',
          base_url: 'http://localhost:11434/v1',
          latency_ms: 14.2,
          available_models: ['llama3.2', 'qwen2.5:7b'],
          message: 'Connected to ollama at http://localhost:11434/v1 (2 model(s) discovered).',
        }),
      })
    );

    await page.goto('/settings');
    await expect(page.locator('h2:has-text("AI & Local LLM Provider Studio")')).toBeVisible();

    // 1. Select Ollama provider -> auto-fills localhost:11434/v1
    await page.locator('form select').selectOption('ollama');
    await expect(page.locator('input[type="url"]')).toHaveValue('http://localhost:11434/v1');

    // 2. Test connection -> discovers local models
    await page.locator('button:has-text("Test Connection")').click();
    await expect(page.locator('text=Connected to ollama')).toBeVisible();
    await page.locator('button:has-text("qwen2.5:7b")').click();

    // 3. Save provider -> confirms update
    await page.locator('button:has-text("Save Provider")').click();
    await expect(page.locator('text=Saved runtime LLM provider: ollama (qwen2.5:7b)')).toBeVisible();
  });
});

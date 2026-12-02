import { defineConfig } from 'orval';

// Source of truth is the real Springdoc build artifact, NOT a copied fixture.
// This tool runs only in CI. It does not publish browser code or enable API routes.
export default defineConfig({
  lanveriqConsole: {
    input: {
      target: '../build/contracts/openapi.json',
    },
    output: {
      target: './generated/lanveriq.ts',
      schemas: './generated/model',
      mode: 'split',
      client: 'react-query',
      httpClient: 'fetch',
      // Generate typed OpenAPI request headers (pagination and CSRF).
      // Orval defaults this to false; keep the generated header checks enabled.
      headers: true,
      // Use Orval's HTTP-method defaults: GET -> useQuery,
      // POST -> useMutation. Forcing useQuery:true globally would
      // incorrectly treat form login/logout POST as cached read hooks.
    },
  },
});

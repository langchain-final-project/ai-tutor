import { useEffect, useRef, useState } from 'react';
import { createDiagnosticHook } from '../../../frontend/src/diagnostic-session';
export type { Diagnostic, DiagnosticTransport } from '../../../frontend/src/diagnostic-session';

export const useDiagnostic = createDiagnosticHook({ useEffect, useRef, useState });

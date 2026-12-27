import { useEffect, useRef, useState } from 'react';
import { createDiagnosticHook } from './diagnostic-session';
export type { Diagnostic, DiagnosticTransport } from './diagnostic-session';

export const useDiagnostic = createDiagnosticHook({ useEffect, useRef, useState });

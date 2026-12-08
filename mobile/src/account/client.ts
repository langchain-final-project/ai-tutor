import { api } from '../api';
import { createAccountApi } from './api';
export const accountApi = createAccountApi(api);

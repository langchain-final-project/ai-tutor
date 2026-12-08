import { api } from '../api';
import { createLearningRecordsApi } from './api';
export const learningRecordsApi = createLearningRecordsApi(api);

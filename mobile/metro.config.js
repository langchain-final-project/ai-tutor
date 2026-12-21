const path = require('path');
const { getDefaultConfig } = require('expo/metro-config');

const config = getDefaultConfig(__dirname);
// 웹과 앱의 질문 화면에서 같은 본문·표 표시 로직 공유
config.watchFolders = [...(config.watchFolders || []), path.resolve(__dirname, '../frontend')];
module.exports = config;

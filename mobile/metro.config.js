const path = require('path');
const { getDefaultConfig } = require('expo/metro-config');

const config = getDefaultConfig(__dirname);
// The web and native question screens use the same pure text/table renderer.
config.watchFolders = [...(config.watchFolders || []), path.resolve(__dirname, '../frontend')];
module.exports = config;

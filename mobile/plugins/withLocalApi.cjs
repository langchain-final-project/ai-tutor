const { withDangerousMod, withAppBuildGradle, withProjectBuildGradle } = require('expo/config-plugins');
const fs = require('node:fs');
const path = require('node:path');

// 디버그 빌드에서만 로컬 개발 서버 연결 허용
// 배포용 설정과 기존 웹·서버 설정 유지
module.exports = (config) => {
  config = withAppBuildGradle(config, (mod) => {
    const marker = '// didgo: shorten Windows C++ object paths';
    if (!mod.modResults.contents.includes(marker)) {
      mod.modResults.contents = mod.modResults.contents.replace(/defaultConfig\s*\{/, `defaultConfig {\n        ${marker}\n        externalNativeBuild {\n            cmake { arguments "-DCMAKE_OBJECT_PATH_MAX=256" }\n        }`);
    }
    const stagingMarker = '// didgo: short app CMake staging directory';
    if (!mod.modResults.contents.includes(stagingMarker)) {
      mod.modResults.contents = mod.modResults.contents.replace(/^android\s*\{/m, `android {
    ${stagingMarker}
    externalNativeBuild {
        cmake { buildStagingDirectory file(rootDir.toString() + '/../.cxx') }
    }`);
    }
    return mod;
  });
  config = withProjectBuildGradle(config, (mod) => {
    const marker = '// didgo: shorten library C++ object paths on Windows';
    if (!mod.modResults.contents.includes(marker)) {
      mod.modResults.contents += `
${marker}
subprojects { subproject ->
    subproject.plugins.withId('com.android.library') {
        subproject.extensions.getByName('androidComponents').finalizeDsl { androidDsl ->
            androidDsl.defaultConfig.externalNativeBuild.cmake.arguments.add('-DCMAKE_OBJECT_PATH_MAX=240')
        }
    }
}
`;
    }
    return mod;
  });
  return withDangerousMod(config, ['android', async (mod) => {
  const folder = path.join(mod.modRequest.platformProjectRoot, 'app/src/debug');
  fs.mkdirSync(folder, { recursive: true });
  fs.writeFileSync(path.join(folder, 'AndroidManifest.xml'),
    '<manifest xmlns:android="http://schemas.android.com/apk/res/android" xmlns:tools="http://schemas.android.com/tools">' +
    '<application android:usesCleartextTraffic="true" tools:targetApi="28" tools:replace="android:usesCleartextTraffic" />' +
    '</manifest>\n');
  return mod;
  }]);
};

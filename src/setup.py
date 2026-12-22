from re import search
from setuptools import setup
import setup_translate

pkg = 'Extensions.tmdb'
with open('tmdb/__init__.py', encoding='utf-8') as f:
    version = search(r'__version__ = "([^"]+)"', f.read()).group(1)  # The version is only kept there.

setup(name='enigma2-plugin-extensions-tmdb',
       version=version,
       description='Show TMDb information',
       package_dir={pkg: 'tmdb'},
       packages=[pkg],
       package_data={pkg: ['images/*.png', '*.png', '*.xml', 'locale/*/LC_MESSAGES/*.mo', 'keymap.xml', 'setup.xml', 'pic/*.png', 'pic/*.jpg']},
       cmdclass=setup_translate.cmdclass,  # for translation
      )

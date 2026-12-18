# NeuroVRAM: one native Arch/CachyOS package; external tools are compiled in-tree.
pkgname=neurovram
pkgver=0.18.0
pkgrel=1
pkgdesc='Offline game texture optimizer with bundled Unreal PAK and IoStore tools'
arch=('x86_64')
url='https://github.com/SametBasturkk/NeuroVRAM'
license=('custom')
depends=('python' 'python-numpy' 'python-pillow' 'tk' 'gcc-libs' 'glibc')
makedepends=('rust' 'base-devel')
source=()
sha256sums=()
options=('!debug' '!strip')

build() {
  cd "$startdir"
  python scripts/build_bundle.py --output "$srcdir/NeuroVRAM"
}

package() {
  install -d "$pkgdir/opt/neurovram" "$pkgdir/usr/bin" "$pkgdir/usr/share/applications"
  cp -a "$srcdir/NeuroVRAM/." "$pkgdir/opt/neurovram/"
  install -Dm755 "$startdir/packaging/neurovram" "$pkgdir/usr/bin/neurovram"
  install -Dm644 "$startdir/packaging/neurovram.desktop" "$pkgdir/usr/share/applications/neurovram.desktop"
  install -Dm644 "$startdir/vendor/UPSTREAM.md" "$pkgdir/usr/share/licenses/neurovram/UPSTREAM.md"
}

# NeuroVRAM: one native Arch/CachyOS package; external tools are compiled in-tree.
pkgname=neurovram
pkgver=0.22.1
pkgrel=1
pkgdesc='Offline game texture optimizer with bundled Unreal PAK and IoStore tools'
arch=('x86_64')
url='https://github.com/SametBasturkk/NeuroVRAM'
license=('custom')
depends=('python' 'python-numpy' 'python-pillow' 'tk' 'gcc-libs' 'glibc' 'icu' 'openssl' 'krb5' 'zlib')
makedepends=('rust' 'base-devel' 'dotnet-sdk')
source=('https://github.com/FabianFG/CUE4Parse/releases/download/1.2.2.202612/CUE4Parse.1.2.2.202612.nupkg')
noextract=('CUE4Parse.1.2.2.202612.nupkg')
sha256sums=('750c768f302361501b0929a467522226759bf1ea3058c3d46ac77599722bf9b8')
options=('!debug' '!strip')

build() {
  cd "$startdir"
  python scripts/build_cue.py "$srcdir/CUE4Parse.1.2.2.202612.nupkg" "$srcdir/cue-publish"
  NEUROVRAM_CUE_PUBLISH="$srcdir/cue-publish" python scripts/build_bundle.py --output "$srcdir/NeuroVRAM"
}

package() {
  install -d "$pkgdir/opt/neurovram" "$pkgdir/usr/bin" "$pkgdir/usr/share/applications"
  cp -a "$srcdir/NeuroVRAM/." "$pkgdir/opt/neurovram/"
  install -Dm755 "$startdir/packaging/neurovram" "$pkgdir/usr/bin/neurovram"
  install -Dm644 "$startdir/packaging/neurovram.desktop" "$pkgdir/usr/share/applications/neurovram.desktop"
  install -Dm644 "$startdir/vendor/UPSTREAM.md" "$pkgdir/usr/share/licenses/neurovram/UPSTREAM.md"
}

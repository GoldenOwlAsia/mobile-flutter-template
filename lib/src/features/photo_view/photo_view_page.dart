import 'package:cached_network_image/cached_network_image.dart';
import 'package:material_ui/material_ui.dart';
import 'package:myapp/core/foldable/foldable_core.dart';
import 'package:myapp/widgets/common/indicator.dart';
import 'package:photo_view/photo_view.dart';
import 'package:photo_view/photo_view_gallery.dart';

class PhotoViewPage extends StatefulWidget {
  const PhotoViewPage({
    super.key,
    this.initialIndex = 0,
    required this.galleryItems,
  });
  final int initialIndex;
  final List<String> galleryItems;

  @override
  State<StatefulWidget> createState() {
    return _PhotoViewPageState();
  }
}

class _PhotoViewPageState extends State<PhotoViewPage> {
  late int currentIndex = widget.initialIndex;
  late PageController pageController;

  @override
  void initState() {
    super.initState();
    pageController = PageController(initialPage: widget.initialIndex);
  }

  @override
  void dispose() {
    pageController.dispose();
    super.dispose();
  }

  void onPageChanged(int index) {
    setState(() {
      currentIndex = index;
    });
  }

  @override
  Widget build(BuildContext context) {
    // In tabletop posture the photo stays on the half that faces the viewer.
    final double? creaseTop = context.separatingHorizontalFeature?.bounds.top;
    return Scaffold(
      backgroundColor: Colors.black,
      body: FoldPaneConfiner(
        duration: Duration.zero,
        child: Stack(
          children: [
            Positioned(
              top: 0,
              left: 0,
              right: 0,
              height: creaseTop,
              bottom: creaseTop == null ? 0 : null,
              child: PhotoViewGallery.builder(
                scrollPhysics: const ClampingScrollPhysics(),
                builder: _buildItem,
                itemCount: widget.galleryItems.length,
                loadingBuilder: (context, event) => const XIndicator(),
                pageController: pageController,
                onPageChanged: onPageChanged,
              ),
            ),
            const SafeArea(
              child: Padding(
                padding: EdgeInsets.only(top: 8, left: 16),
                child: BackButton(color: Colors.white),
              ),
            ),
          ],
        ),
      ),
    );
  }

  PhotoViewGalleryPageOptions _buildItem(BuildContext context, int index) {
    final String item = widget.galleryItems[index];

    return PhotoViewGalleryPageOptions(
      imageProvider: CachedNetworkImageProvider(item),
      initialScale: PhotoViewComputedScale.contained,
      minScale: PhotoViewComputedScale.contained,
      maxScale: PhotoViewComputedScale.covered * 1.5,
    );
  }
}

"""Line style plugins. Each module here registers one or more styles with
style_registry.register(LineStyle(...)); see style_registry.py for the rules.
builtin.py is loaded first, the others in name order."""

# The exe cannot list this folder, so the modules shipped with it are named here too.
BUNDLED = ('tree', 'scribble', 'circle_spiral', 'flowfield', 'harmonograph', 'spiral_dots',
            'pattern_art', 'outline_fill', 'subject')
